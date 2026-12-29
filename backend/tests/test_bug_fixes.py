"""Regressions: unsigned webhooks, the BERTHED e-mail and the health probe's error text."""
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from httpx import ASGITransport, AsyncClient

from app import main
from app.config import settings
from app.services import zatca_integration as z
from app.tasks import notification_consumer as nc
from tests.fakes import factory, result, session


@pytest.mark.parametrize(("environment", "accepted"), [("development", True), ("staging", False), ("production", False)])
def test_without_a_secret_only_development_accepts_a_webhook(monkeypatch, environment, accepted):
    monkeypatch.setattr(settings, "ZATCA_WEBHOOK_SECRET", "")
    monkeypatch.setattr(settings, "ENVIRONMENT", environment)
    assert z.verify_webhook_signature(b"body", "") is accepted


async def test_berthed_vessel_sends_the_approval_email(monkeypatch):
    agent = SimpleNamespace(email="a@example.test", name="A", phone="+1")
    vessel = SimpleNamespace(shipping_agent=agent, vessel_name="V", voyage_number="1", berth_assigned="B1", eta=None)
    db = session()
    # Like a real AsyncSession: once a query has run, begin() is refused.
    real_begin, used = db.begin, []

    async def execute(*a, **k):
        used.append(True)
        return result(vessel)

    def begin():
        if used:
            raise RuntimeError("A transaction is already begun on this Session.")
        return real_begin()

    db.execute.side_effect, db.begin = execute, begin
    lookup = session()
    lookup.execute.return_value = result(vessel)
    # the first session opened is the contact lookup, the second one sends
    sessions = iter([lookup, db])
    monkeypatch.setattr(nc, "AsyncSessionLocal", lambda: factory(next(sessions))())
    sent = AsyncMock()
    monkeypatch.setattr(nc, "notification_service", sent)
    await nc._dispatch("vessel.arrivals", {"event_type": "STATUS_CHANGED", "vessel_call_id": str(uuid.uuid4()), "new_status": "BERTHED"}, AsyncMock())
    sent.send_vessel_call_approved.assert_awaited_once()


async def test_readiness_does_not_show_error_details(monkeypatch):
    engine = MagicMock()
    engine.connect = MagicMock(side_effect=OSError("password for user pcs at 10.0.0.5"))
    monkeypatch.setattr(main, "engine", engine)
    redis = AsyncMock()
    redis.ping.side_effect = OSError("redis://:hunter2@cache")
    main.app.state.redis, main.app.state.kafka_producer = redis, AsyncMock()
    async with AsyncClient(transport=ASGITransport(app=main.app), base_url="http://localhost") as client:
        reply = await client.get("/health/ready")
    assert reply.status_code == 503
    assert reply.json()["checks"] == {"database": "error", "redis": "error", "kafka": "ok"}
