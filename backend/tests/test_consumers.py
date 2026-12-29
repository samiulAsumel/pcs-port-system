"""Kafka notification handlers and the AIS poller, with fake database and broker."""
import asyncio
import json
import uuid
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.tasks import ais_consumer as ais
from app.tasks import notification_consumer as nc
from tests.fakes import factory, result, session

ID = str(uuid.uuid4())
AGENT = SimpleNamespace(email="a@example.test", name="A", phone="+1")
WHEN = datetime(2026, 5, 29, 12, 0, tzinfo=timezone.utc)
VESSEL = SimpleNamespace(shipping_agent=AGENT, vessel_name="V", voyage_number="1", berth_assigned=None, eta=WHEN)
MANIFEST = SimpleNamespace(submitted_by_stakeholder=AGENT)
ITEM = SimpleNamespace(consignee_name="C", bill_of_lading_number="BL1", manifest_id=ID, manifest=MANIFEST)


@pytest.fixture()
def sent(monkeypatch):
    service = AsyncMock()
    monkeypatch.setattr(nc, "notification_service", service)
    return service


def database(monkeypatch, module, one=None, many=()):
    db = session()
    db.execute.return_value = result(one, many)
    monkeypatch.setattr(module, "AsyncSessionLocal", factory(db))
    return db


@pytest.mark.parametrize(("topic", "payload", "row", "method"), [
    ("vessel.arrivals", {"event_type": "ETA_UPDATED", "vessel_call_id": ID, "old_eta": "2026-05-29T12:00:00Z", "new_eta": "2026-05-29T14:00:00Z"}, VESSEL, "send_vessel_eta_update"),
    ("vessel.arrivals", {"event_type": "STATUS_CHANGED", "vessel_call_id": ID, "new_status": "BERTHED"}, VESSEL, "send_vessel_call_approved"),
    ("container.releases", {"event_type": "STATUS_UPDATED", "container_number": "MSCU1234566", "new_status": "AVAILABLE_FOR_PICKUP"}, ITEM, "send_container_available"),
    ("container.releases", {"event_type": "CONTAINER_RELEASED", "container_number": "MSCU1234566"}, ITEM, "send_delivery_order"),
    ("customs.declarations", {"event_type": "STATUS_UPDATED", "new_status": "HELD", "manifest_id": ID}, MANIFEST, "send_customs_clearance"),
])
async def test_event_reaches_the_right_notification(monkeypatch, sent, topic, payload, row, method):
    database(monkeypatch, nc, row)
    await nc._dispatch(topic, payload, AsyncMock())
    getattr(sent, method).assert_awaited_once()


@pytest.mark.parametrize(("topic", "payload"), [
    ("vessel.arrivals", {"event_type": "ETA_UPDATED"}),
    ("vessel.arrivals", {"event_type": "ETA_UPDATED", "vessel_call_id": "not-a-uuid"}),
    ("vessel.arrivals", {"event_type": "STATUS_CHANGED", "vessel_call_id": ID, "new_status": "DEPARTED"}),
    ("container.releases", {"event_type": "STATUS_UPDATED", "new_status": "DISCHARGED"}),
    ("container.releases", {"event_type": "CONTAINER_RELEASED", "container_number": "X"}),
    ("customs.declarations", {"event_type": "OTHER"}),
    ("customs.declarations", {"event_type": "STATUS_UPDATED", "new_status": "PENDING"}),
    ("customs.declarations", {"event_type": "STATUS_UPDATED", "new_status": "HELD", "manifest_id": "bad"}),
    ("unknown.topic", {}),
])
async def test_irrelevant_or_incomplete_event_sends_nothing(monkeypatch, sent, topic, payload):
    database(monkeypatch, nc, None)
    await nc._dispatch(topic, payload, AsyncMock())
    assert not sent.mock_calls


async def test_a_failing_handler_does_not_stop_the_consumer(monkeypatch, sent):
    monkeypatch.setattr(nc, "_handle_customs_event", AsyncMock(side_effect=ValueError("bad")))
    await nc._dispatch("customs.declarations", {}, AsyncMock())


class FakeConsumer:
    def __init__(self, *a, **k):
        self.messages = [SimpleNamespace(topic="t", value=b"not json"), SimpleNamespace(topic="t", value=json.dumps({"event_type": "E"}).encode())]
        self.start, self.stop, self.commit = AsyncMock(), AsyncMock(), AsyncMock()

    async def __aiter__(self):
        for message in self.messages:
            yield message


async def test_consumer_commits_good_and_bad_messages(monkeypatch):
    consumer = FakeConsumer()
    monkeypatch.setattr(nc, "AIOKafkaConsumer", lambda *a, **k: consumer)
    redis = AsyncMock()
    await nc._consumer_loop(redis)
    assert consumer.commit.await_count == 2
    consumer.stop.assert_awaited_once()
    redis.set.assert_awaited_once()


@pytest.mark.parametrize(("module", "name"), [(nc, "notification"), (ais, "ais")])
async def test_health_before_first_run(module, name):
    redis = AsyncMock()
    redis.get.return_value = None
    health = await getattr(module, f"get_{name}_health")(redis)
    assert health["status"] == "never_run"
    redis.get.return_value = '{"status": "ok"}'
    assert (await getattr(module, f"get_{name}_health")(redis))["status"] == "ok"


@pytest.mark.parametrize(("module", "name"), [(nc, "notification"), (ais, "ais")])
async def test_background_task_starts_and_stops(monkeypatch, module, name):
    async def forever(*a):
        await asyncio.Event().wait()

    monkeypatch.setattr(module, "_consumer_loop", forever)
    app = SimpleNamespace(state=SimpleNamespace(redis=AsyncMock(), kafka_producer=AsyncMock()))
    getattr(module, f"start_{name}_consumer")(app)
    await asyncio.sleep(0)
    await getattr(module, f"stop_{name}_consumer")(app)
    assert getattr(app.state, f"{name}_consumer_task").cancelled()


async def test_ais_poll_counts_updates_and_survives_one_failure(monkeypatch):
    database(monkeypatch, ais, many=[SimpleNamespace(imo_number="1"), SimpleNamespace(imo_number="2")])
    service = MagicMock()
    service.fetch_vessel_positions = AsyncMock(return_value=[SimpleNamespace(imo="1", mmsi="m"), SimpleNamespace(imo="2", mmsi="m")])
    service.update_vessel_eta_from_ais = AsyncMock(side_effect=[True, ValueError("bad")])
    assert await ais._poll_once(service, AsyncMock(), AsyncMock()) == (2, 1)


async def test_ais_poll_with_no_vessels_asks_nothing(monkeypatch):
    database(monkeypatch, ais)
    assert await ais._poll_once(MagicMock(), AsyncMock(), AsyncMock()) == (0, 0)


async def test_ais_loop_records_an_error_and_keeps_going(monkeypatch):
    monkeypatch.setattr(ais, "_poll_once", AsyncMock(side_effect=[ValueError("down"), (1, 0)]))
    monkeypatch.setattr(ais.asyncio, "sleep", AsyncMock(side_effect=[None, asyncio.CancelledError()]))
    redis = AsyncMock()
    with pytest.raises(asyncio.CancelledError):
        await ais._consumer_loop(redis, AsyncMock())
    assert [json.loads(c.args[1])["status"] for c in redis.set.await_args_list] == ["error", "ok"]
