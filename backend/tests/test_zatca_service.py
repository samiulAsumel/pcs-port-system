"""Customs integration: retries, webhook signature and status sync. No real ZATCA call."""
import hashlib
import hmac
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest

from app.config import settings
from app.services import zatca_integration as z
from tests.fakes import result, session


def manifest(**extra):
    item = SimpleNamespace(hs_code="87032310", commodity_description="car", weight_kg=10, origin_country=None,
                           bill_of_lading_number="BL1", container_number="MSCU1234566", customs_status=z.ItemCustomsStatus.PENDING)
    vessel = SimpleNamespace(purpose=SimpleNamespace(value="x"), vessel_name="V", voyage_number="1")
    data = dict(id=uuid.uuid4(), manifest_number="M 1", customs_status=z.ManifestCustomsStatus.PENDING, items=[item], vessel_call=vessel)
    return SimpleNamespace(**{**data, **extra})


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    monkeypatch.setattr(z.asyncio, "sleep", AsyncMock())


@pytest.fixture()
def zatca(monkeypatch):
    replies = []
    real = httpx.AsyncClient

    def handler(request):
        status, body = replies.pop(0)
        return httpx.Response(status, json=body)

    monkeypatch.setattr(z.httpx, "AsyncClient", lambda **k: real(transport=httpx.MockTransport(handler)))
    return replies


@pytest.mark.parametrize(("raw", "shown"), [("87032310", "8703.23.10"), ("8703.23", "8703.23"), ("8703", "8703")])
def test_hs_code_format(raw, shown):
    assert z._format_hs_code(raw) == shown


def test_declaration_lists_every_item():
    declaration = z._manifest_to_declaration(manifest())
    assert declaration.items[0].originCountry == "XX"
    assert declaration.manifestNumber == "M 1"


def test_webhook_signature(monkeypatch):
    monkeypatch.setattr(settings, "ZATCA_WEBHOOK_SECRET", "s3cret")
    good = hmac.new(b"s3cret", b"body", hashlib.sha256).hexdigest()
    assert z.verify_webhook_signature(b"body", good)
    assert not z.verify_webhook_signature(b"body changed", good)
    assert not z.verify_webhook_signature(b"body", "")


async def test_token_is_fetched_then_cached(zatca):
    zatca.append((200, {"access_token": "t", "expires_in": 3600}))
    redis = AsyncMock()
    redis.get.return_value = None
    assert await z.ZATCACustomsService().get_access_token(redis) == "t"
    assert redis.set.await_args.kwargs["ex"] == 3540
    redis.get.return_value = b"cached"
    assert await z.ZATCACustomsService().get_access_token(redis) == "cached"


async def test_server_errors_are_retried_and_client_errors_are_not(zatca):
    service = z.ZATCACustomsService()
    redis = AsyncMock()
    redis.get.return_value = "token"
    zatca.extend([(503, {}), (200, {"statusCode": "00"})])
    assert (await service.get_declaration_status(redis, "R")).status_code == "00"
    zatca.append((400, {}))
    with pytest.raises(httpx.HTTPStatusError):
        await service.get_declaration_status(redis, "R")


async def test_submit_stores_the_reference(zatca):
    zatca.append((200, {"referenceNumber": "R1"}))
    redis = AsyncMock()
    redis.get.return_value = "token"
    assert (await z.ZATCACustomsService().submit_declaration(redis, manifest())).zatca_reference == "R1"
    redis.set.assert_awaited_once()


async def test_timeouts_give_up_after_three_tries():
    call = AsyncMock(side_effect=httpx.ReadTimeout("slow"))
    with pytest.raises(httpx.ReadTimeout):
        await z._with_retries(call)
    assert call.await_count == 3


async def test_mock_service_answers_the_same_for_the_same_reference():
    service, redis = z.MockZATCACustomsService(), AsyncMock()
    reference = (await service.submit_declaration(redis, manifest())).zatca_reference
    assert reference == "SADAN-M1"
    first = await service.get_declaration_status(redis, reference)
    assert (await service.get_declaration_status(redis, reference)).status_code == first.status_code


async def test_cleared_status_releases_the_containers():
    row, redis, kafka = manifest(), AsyncMock(), AsyncMock()
    redis.get.return_value = b"R1"
    service = AsyncMock()
    service.get_declaration_status.return_value = SimpleNamespace(status_code="00", duties_assessed_sar=None)
    assert await z._sync_loop(service, session(result(many=[row])), redis, kafka) == (1, 1)
    assert row.items[0].customs_status == z.ItemCustomsStatus.CLEARED
    assert kafka.send.await_count == 2


async def test_sync_skips_a_missing_reference_and_a_failed_check():
    redis, service = AsyncMock(), AsyncMock()
    redis.get.side_effect = [None, "R2"]
    service.get_declaration_status.side_effect = RuntimeError("down")
    assert await z._sync_loop(service, session(result(many=[manifest(), manifest()])), redis, AsyncMock()) == (2, 0)


def test_real_service_needs_credentials(monkeypatch):
    monkeypatch.setattr(settings, "ZATCA_USE_MOCK", False)
    monkeypatch.setattr(settings, "ZATCA_CLIENT_ID", "")
    assert isinstance(z.get_zatca_service(), z.MockZATCACustomsService)
    monkeypatch.setattr(settings, "ZATCA_CLIENT_ID", "id")
    assert isinstance(z.get_zatca_service(), z.ZATCACustomsService)
