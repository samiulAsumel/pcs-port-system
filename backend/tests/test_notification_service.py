"""Sending, retrying and logging of notifications. No real network or AWS call is made."""
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest

from app.config import settings
from app.models.notification import NotificationChannel, NotificationStatus
from app.services import notification_service as ns
from tests.fakes import result, session

WHEN = datetime(2026, 5, 29, 12, 0, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def configured(monkeypatch):
    monkeypatch.setattr(ns, "_RETRY_DELAYS", (0, 0))
    for name, value in {"NOTIFICATIONS_ENABLED": True, "SES_FROM_EMAIL": "pcs@example.test", "UNIFONIC_APP_SID": "sid",
                        "WHATSAPP_API_TOKEN": "token", "WHATSAPP_PHONE_NUMBER_ID": "123"}.items():
        monkeypatch.setattr(settings, name, value)


@pytest.fixture()
def ses(monkeypatch):
    client = MagicMock()
    monkeypatch.setattr(ns.boto3, "client", lambda *a, **k: client)
    return client


@pytest.fixture()
def web(monkeypatch):
    """Record outgoing HTTP calls; `web.reply` chooses the answer."""
    calls = []
    calls_reply = {"status": 200, "json": {"success": True}}
    real = httpx.AsyncClient

    def handler(request):
        calls.append(request)
        return httpx.Response(calls_reply["status"], json=calls_reply["json"])

    monkeypatch.setattr(ns.httpx, "AsyncClient", lambda **k: real(transport=httpx.MockTransport(handler)))
    return calls, calls_reply


def deps():
    redis = AsyncMock()
    redis.get.return_value = None
    db = session()
    db.execute.return_value = result(None)
    return db, redis


def logged(db):
    return [(c.args[0].channel, c.args[0].status) for c in db.add.call_args_list]


def test_render_keeps_unknown_placeholders():
    assert ns._render("Hello {name}, box {box}", {"name": "Ali"}) == "Hello Ali, box {box}"


async def test_eta_update_emails_in_both_languages(ses):
    db, redis = deps()
    await ns.notification_service.send_vessel_eta_update(
        recipient_email="a@example.test", recipient_name="A", vessel_name="V", imo_number="9654321",
        voyage_number="1", old_eta=WHEN, new_eta=WHEN, db=db, redis=redis)
    assert ses.send_email.call_count == 2
    assert logged(db) == [(NotificationChannel.EMAIL, NotificationStatus.SENT)] * 2


async def test_vessel_approval_emails_the_agent(ses):
    db, redis = deps()
    await ns.notification_service.send_vessel_call_approved(
        recipient_email="a@example.test", recipient_name="A", vessel_name="V", voyage_number="1",
        berth_assigned="B1", eta=WHEN, db=db, redis=redis)
    assert ses.send_email.call_args.kwargs["Destination"] == {"ToAddresses": ["a@example.test"]}


@pytest.mark.parametrize("status", ["CLEARED", "HELD", "INSPECTION"])
async def test_customs_result_sends_email_and_sms(ses, web, status):
    db, redis = deps()
    await ns.notification_service.send_customs_clearance(
        recipient_email="a@example.test", recipient_name="A", recipient_phone="+966500000000",
        container_number="MSCU1234566", bl_number="BL1", customs_status=status, zatca_reference="Z1",
        duties_sar=1234.5, inspection_location=None, hold_reason=None, db=db, redis=redis)
    assert ses.send_email.call_count == 1
    assert len(web[0]) == 1
    assert all(state == NotificationStatus.SENT for _, state in logged(db))


async def test_available_container_uses_sms_whatsapp_and_email(ses, web):
    db, redis = deps()
    await ns.notification_service.send_container_available(
        consignee_name="C", recipient_email="a@example.test", recipient_phone="+966500000000",
        container_number="MSCU1234566", bl_number="BL1", gate_number="G1", valid_until=WHEN, db=db, redis=redis)
    assert len(web[0]) == 2
    assert ses.send_email.call_count == 1


async def test_delivery_order_attaches_a_pdf(ses):
    db, redis = deps()
    await ns.notification_service.send_delivery_order(
        recipient_email="a@example.test", consignee_name="C", container_number="MSCU1234566",
        bl_number="BL1", release_date=WHEN, db=db, redis=redis)
    raw = ses.send_raw_email.call_args.kwargs["RawMessage"]["Data"]
    assert "DO-MSCU1234566-20260529.pdf" in raw


async def test_provider_rejection_is_retried_three_times_and_logged_as_failed(web):
    calls, reply = web
    reply["json"] = {"success": False, "message": "no credit"}
    db, redis = deps()
    await ns.notification_service._send_sms(to="+1", event_type="CUSTOMS_HELD", variables={}, language="ar", db=db, redis=redis)
    assert len(calls) == 3
    assert logged(db) == [(NotificationChannel.SMS, NotificationStatus.FAILED)]


async def test_whatsapp_falls_back_to_meta_without_unifonic(web, monkeypatch):
    monkeypatch.setattr(settings, "UNIFONIC_APP_SID", "")
    db, redis = deps()
    await ns.notification_service._send_whatsapp(to="+1", event_type="CONTAINER_AVAILABLE", variables={}, language="ar", db=db, redis=redis)
    assert web[0][0].url.host == "graph.facebook.com"


@pytest.mark.parametrize("send", ["_send_email", "_send_sms", "_send_whatsapp"])
async def test_disabled_notifications_are_only_recorded(monkeypatch, send):
    monkeypatch.setattr(settings, "NOTIFICATIONS_ENABLED", False)
    db, redis = deps()
    await getattr(ns.notification_service, send)(to="x", event_type="E", variables={}, language="en", db=db, redis=redis)
    assert [state for _, state in logged(db)] == [NotificationStatus.PENDING]


async def test_stored_template_wins_and_is_cached():
    db, redis = deps()
    db.execute.return_value = result(MagicMock(subject="S", body="B", id="11111111-1111-1111-1111-111111111111"))
    entry = await ns.notification_service._resolve_template("E", NotificationChannel.EMAIL, "en", redis, db)
    assert entry["body"] == "B"
    redis.set.assert_awaited_once()


async def test_unknown_template_uses_the_event_name():
    db, redis = deps()
    entry = await ns.notification_service._resolve_template("NO_SUCH", NotificationChannel.EMAIL, "en", redis, db)
    assert entry == {"subject": "No Such", "body": "NO_SUCH", "id": ""}


@pytest.mark.parametrize("adapter,method,blank", [
    (ns._SESAdapter, "send", "SES_FROM_EMAIL"), (ns._UnifonicAdapter, "send_sms", "UNIFONIC_APP_SID"),
    (ns._UnifonicAdapter, "send_whatsapp", "UNIFONIC_APP_SID"), (ns._WhatsAppAdapter, "send", "WHATSAPP_API_TOKEN")])
async def test_missing_configuration_refuses_to_send(monkeypatch, adapter, method, blank):
    monkeypatch.setattr(settings, blank, "")
    args = ("x", "s", "b") if adapter is ns._SESAdapter else ("x", "b")
    with pytest.raises(RuntimeError):
        await getattr(adapter(), method)(*args)
