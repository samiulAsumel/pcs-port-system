"""Vessel call rules: duplicates, allowed status changes, closed calls and caching."""
import json
import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException

from app.models.vessel import VesselCall, VesselStatus
from app.services import vessel_service as vs
from tests.fakes import result, session

NOW = datetime.now(timezone.utc)
ID = uuid.uuid4()


def vessel(status=VesselStatus.EXPECTED, **extra):
    v = VesselCall()
    v.id, v.status, v.imo_number, v.vessel_name, v.ata, v.atd = ID, status, "9654321", "V", None, None
    v.eta, v.etd, v.berth_assigned, v.draft_max = NOW + timedelta(days=1), None, None, 12.0
    v.vessel_type = v.purpose = MagicMock(value="x")
    v.shipping_agent_id = uuid.uuid4()
    for name, value in extra.items():
        setattr(v, name, value)
    return v


@pytest.fixture(autouse=True)
def plain_response(monkeypatch):
    """The response schema is tested by the schema itself; here only the row matters."""
    model = MagicMock()
    model.model_validate.side_effect = lambda row: MagicMock(row=row, model_dump=lambda **k: {}, model_dump_json=lambda: "{}")
    monkeypatch.setattr(vs, "VesselCallResponse", model)
    return model


def change(status):
    return MagicMock(status=status, timestamp=NOW, changed_by="op", notes=None)


async def test_unknown_vessel_call_is_404():
    db = session(result(None))
    with pytest.raises(HTTPException) as refused:
        await vs.get_vessel_call(db, AsyncMock(get=AsyncMock(return_value=None)), ID)
    assert refused.value.status_code == 404


async def test_duplicate_voyage_is_refused():
    with pytest.raises(HTTPException) as refused:
        await vs.create_vessel_call(session(result(vessel())), AsyncMock(), AsyncMock(), MagicMock(imo_number="9654321", voyage_number="1"))
    assert refused.value.status_code == 409


@pytest.mark.parametrize("old", list(VesselStatus))
@pytest.mark.parametrize("new", list(VesselStatus))
async def test_only_listed_status_changes_are_accepted(old, new):
    row, kafka = vessel(old), AsyncMock()
    call = vs.update_vessel_status(session(result(row)), kafka, AsyncMock(), ID, change(new))
    if new in vs._TRANSITIONS[old]:
        await call
        assert row.status == new
        kafka.send.assert_awaited_once()
    else:
        with pytest.raises(HTTPException) as refused:
            await call
        assert refused.value.status_code == 422
        assert row.status == old


@pytest.mark.parametrize("status", [VesselStatus.DEPARTED, VesselStatus.CANCELLED])
async def test_closed_call_cannot_be_edited(status):
    with pytest.raises(HTTPException) as refused:
        await vs.update_vessel_call(session(result(vessel(status))), AsyncMock(), ID, MagicMock())
    assert refused.value.detail["error"] == "vessel_call_closed"


async def test_draft_above_the_maximum_is_refused():
    with pytest.raises(HTTPException) as refused:
        await vs.update_vessel_call(session(result(vessel())), AsyncMock(), ID, MagicMock(draft_arrival=12.1))
    assert refused.value.detail["error"] == "draft_exceeds_maximum"


async def test_edit_saves_changes_and_clears_the_cache():
    row, redis = vessel(), AsyncMock()
    data = MagicMock(draft_arrival=11.0, model_dump=lambda **k: {"draft_arrival": 11.0})
    await vs.update_vessel_call(session(result(row)), redis, ID, data)
    assert row.draft_arrival == 11.0
    redis.delete.assert_awaited_once()


async def test_cancel_rules():
    kafka, redis = AsyncMock(), AsyncMock()
    row = vessel()
    await vs.cancel_vessel_call(session(result(row)), kafka, redis, ID, "op")
    assert row.status == VesselStatus.CANCELLED
    await vs.cancel_vessel_call(session(result(row)), kafka, redis, ID, "op")
    assert kafka.send.await_count == 1
    with pytest.raises(HTTPException):
        await vs.cancel_vessel_call(session(result(vessel(VesselStatus.DEPARTED))), kafka, redis, ID, "op")


async def test_broker_failure_does_not_fail_the_change():
    kafka = AsyncMock()
    kafka.send.side_effect = RuntimeError("down")
    await vs.cancel_vessel_call(session(result(vessel())), kafka, AsyncMock(), ID, "op")


async def test_list_counts_pages():
    total = MagicMock()
    total.scalar_one.return_value = 41
    out = MagicMock()
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(vs, "VesselCallListResponse", lambda **k: out.seen(**k))
        await vs.list_vessel_calls(session(total, result(many=[vessel()])), VesselStatus.EXPECTED, NOW, NOW, page=1, size=20)
    assert out.seen.call_args.kwargs["pages"] == 3


async def test_upcoming_arrivals_are_cached():
    redis = AsyncMock()
    redis.get.return_value = None
    assert len(await vs.get_upcoming_arrivals(session(result(many=[vessel()])), redis)) == 1
    redis.set.assert_awaited_once()
    redis.get.return_value = json.dumps([{}, {}])
    assert len(await vs.get_upcoming_arrivals(session(), redis)) == 2
