"""Business logic for vessel call operations.

Design principles
-----------------
1. Service functions own all database + cache + event-bus writes for a given
   operation so routers stay thin (auth + param parsing + response).
2. Functions return Pydantic ``VesselCallResponse`` objects rather than ORM
   instances — this means cache hits and DB hits both return the same type
   and the router never touches SQLAlchemy internals.
3. Kafka publish failures are logged but never fail the API request — the
   PostgreSQL record is the authoritative source of truth.  The NOC can replay
   events from the DB if needed.
4. All timestamps are stored and compared in UTC.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

import structlog
from aiokafka import AIOKafkaProducer
from fastapi import HTTPException, status
from redis.asyncio import Redis
from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.vessel import VesselCall, VesselStatus
from app.schemas.vessel import (
    VesselCallCreate,
    VesselCallListResponse,
    VesselCallResponse,
    VesselCallUpdate,
    VesselStatusUpdate,
)

logger = structlog.get_logger(__name__)

# ── Constants ─────────────────────────────────────────────────────────────────

KAFKA_TOPIC = "vessel.arrivals"

_CACHE_SINGLE_TTL = 300      # 5 minutes — individual vessel call
_CACHE_UPCOMING_TTL = 60     # 1 minute — upcoming arrivals list (changes frequently)
_UPCOMING_HOURS = 48         # window used by the /upcoming endpoint

# ── Valid status transitions ──────────────────────────────────────────────────
# Enforced at service level; the DB has no knowledge of ordering.
_TRANSITIONS: dict[VesselStatus, frozenset[VesselStatus]] = {
    VesselStatus.EXPECTED:    frozenset({VesselStatus.AT_ANCHORAGE, VesselStatus.CANCELLED}),
    VesselStatus.AT_ANCHORAGE: frozenset({VesselStatus.BERTHED,      VesselStatus.CANCELLED}),
    VesselStatus.BERTHED:     frozenset({VesselStatus.DEPARTED,      VesselStatus.CANCELLED}),
    VesselStatus.DEPARTED:    frozenset(),   # terminal — vessel has left
    VesselStatus.CANCELLED:   frozenset(),   # terminal — call was cancelled
}


# =============================================================================
# Internal helpers
# =============================================================================

def _cache_key(vessel_call_id: uuid.UUID) -> str:
    return f"pcs:vessel:{vessel_call_id}"


async def _fetch_or_404(db: AsyncSession, vessel_call_id: uuid.UUID) -> VesselCall:
    """Load a VesselCall from the DB or raise HTTP 404."""
    result = await db.execute(
        select(VesselCall).where(VesselCall.id == vessel_call_id)
    )
    vessel = result.scalar_one_or_none()
    if vessel is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "error": "vessel_call_not_found",
                "message": (
                    f"No vessel call found with id '{vessel_call_id}'. "
                    f"لم يتم العثور على نداء السفينة المطلوب"
                ),
                "vessel_call_id": str(vessel_call_id),
            },
        )
    return vessel


async def _invalidate_cache(redis: Redis, vessel_call_id: uuid.UUID) -> None:
    """Delete single-call and upcoming-list cache entries."""
    await redis.delete(_cache_key(vessel_call_id), "pcs:vessels:upcoming")


async def _publish(
    kafka: AIOKafkaProducer,
    event_type: str,
    vessel: VesselCall,
    **extra: object,
) -> None:
    """Publish a vessel.arrivals Kafka event.

    The Kafka message key is the IMO number so all events for a given vessel
    land on the same partition, preserving per-vessel ordering.

    Exceptions are caught and logged; callers should not abort on Kafka failure
    because the DB record is already committed at this point.
    """
    event: dict[str, object] = {
        "event_type": event_type,
        "event_time": datetime.now(timezone.utc).isoformat(),
        "vessel_call_id": str(vessel.id),
        "imo_number": vessel.imo_number,
        "vessel_name": vessel.vessel_name,
        "vessel_type": vessel.vessel_type.value,
        "eta": vessel.eta.isoformat() if vessel.eta else None,
        "etd": vessel.etd.isoformat() if vessel.etd else None,
        "status": vessel.status.value,
        "berth_assigned": vessel.berth_assigned,
        "purpose": vessel.purpose.value,
        "shipping_agent_id": str(vessel.shipping_agent_id),
        **extra,
    }
    try:
        await kafka.send(
            KAFKA_TOPIC,
            key=vessel.imo_number.encode("utf-8"),
            value=json.dumps(event, default=str).encode("utf-8"),
        )
    except Exception as exc:
        logger.error(
            "kafka_publish_failed",
            topic=KAFKA_TOPIC,
            event_type=event_type,
            vessel_call_id=str(vessel.id),
            error=str(exc),
        )
        # Do not propagate — the port NOC can replay from DB.  A Kafka hiccup
        # must never roll back a successfully persisted vessel call.


# =============================================================================
# Public service functions
# =============================================================================

async def create_vessel_call(
    db: AsyncSession,
    kafka: AIOKafkaProducer,
    redis: Redis,
    data: VesselCallCreate,
) -> VesselCallResponse:
    """Register a new pre-arrival notification.

    Checks for an active duplicate voyage (same IMO + voyage_number within the
    last 30 days) to prevent double-submission by agents.  On success the call
    is persisted to PostgreSQL and a ``VESSEL_CALL_CREATED`` event is published
    to the ``vessel.arrivals`` Kafka topic.
    """
    log = logger.bind(imo=data.imo_number, voyage=data.voyage_number)

    # ── Duplicate voyage guard ────────────────────────────────────────────────
    window_start = datetime.now(timezone.utc) - timedelta(days=30)
    dup = (
        await db.execute(
            select(VesselCall).where(
                and_(
                    VesselCall.imo_number == data.imo_number,
                    VesselCall.voyage_number == data.voyage_number,
                    VesselCall.status.in_([
                        VesselStatus.EXPECTED,
                        VesselStatus.AT_ANCHORAGE,
                        VesselStatus.BERTHED,
                    ]),
                    VesselCall.created_at >= window_start,
                )
            )
        )
    ).scalar_one_or_none()

    if dup is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error": "duplicate_voyage",
                "message": (
                    f"An active vessel call already exists for IMO {data.imo_number} "
                    f"voyage {data.voyage_number}. Use the existing call or cancel it first. "
                    f"رحلة نشطة موجودة بالفعل لهذه السفينة"
                ),
                "existing_vessel_call_id": str(dup.id),
            },
        )

    # ── Persist ───────────────────────────────────────────────────────────────
    vessel = VesselCall(**data.model_dump())
    db.add(vessel)
    # flush → INSERT reaches the DB (within current transaction) and PostgreSQL
    # assigns server defaults; refresh → load those defaults back into the ORM object.
    await db.flush()
    await db.refresh(vessel)

    # ── Kafka + cache ─────────────────────────────────────────────────────────
    await _publish(kafka, "VESSEL_CALL_CREATED", vessel)
    await redis.delete("pcs:vessels:upcoming")

    response = VesselCallResponse.model_validate(vessel)
    log.info("vessel_call_created", vessel_call_id=str(vessel.id))
    return response


async def get_vessel_call(
    db: AsyncSession,
    redis: Redis,
    vessel_call_id: uuid.UUID,
) -> VesselCallResponse:
    """Fetch a single vessel call, serving from Redis cache when available.

    Cache key: ``pcs:vessel:{vessel_call_id}``   TTL: 300 s
    On a cache miss the result is written back before returning.
    """
    key = _cache_key(vessel_call_id)
    cached = await redis.get(key)
    if cached:
        logger.debug("vessel_call_cache_hit", vessel_call_id=str(vessel_call_id))
        return VesselCallResponse.model_validate_json(cached)

    vessel = await _fetch_or_404(db, vessel_call_id)
    response = VesselCallResponse.model_validate(vessel)

    await redis.set(key, response.model_dump_json(), ex=_CACHE_SINGLE_TTL)
    logger.debug("vessel_call_cache_miss", vessel_call_id=str(vessel_call_id))
    return response


async def list_vessel_calls(
    db: AsyncSession,
    status_filter: Optional[VesselStatus] = None,
    date_from: Optional[datetime] = None,
    date_to: Optional[datetime] = None,
    page: int = 1,
    size: int = 20,
) -> VesselCallListResponse:
    """Return a paginated, filtered list of vessel calls ordered by ETA ascending.

    Port planners use this as their primary operations view: next arrivals first.
    Maximum page size is capped at 100 to protect the DB under load.
    """
    size = min(size, 100)
    offset = (page - 1) * size

    conditions = []
    if status_filter is not None:
        conditions.append(VesselCall.status == status_filter)
    if date_from is not None:
        conditions.append(VesselCall.eta >= date_from)
    if date_to is not None:
        conditions.append(VesselCall.eta <= date_to)

    where = and_(*conditions) if conditions else True  # type: ignore[arg-type]

    total: int = (
        await db.execute(select(func.count()).select_from(VesselCall).where(where))
    ).scalar_one()

    rows = (
        await db.execute(
            select(VesselCall)
            .where(where)
            .order_by(VesselCall.eta.asc())
            .offset(offset)
            .limit(size)
        )
    ).scalars().all()

    return VesselCallListResponse(
        items=[VesselCallResponse.model_validate(v) for v in rows],
        total=total,
        page=page,
        size=size,
        pages=max(1, (total + size - 1) // size),
    )


async def get_upcoming_arrivals(
    db: AsyncSession,
    redis: Redis,
) -> list[VesselCallResponse]:
    """Return vessels arriving in the next 48 hours, from cache when possible.

    Cache key: ``pcs:vessels:upcoming``   TTL: 60 s
    The short TTL ensures new pre-arrival submissions appear promptly.
    """
    cached = await redis.get("pcs:vessels:upcoming")
    if cached:
        logger.debug("upcoming_arrivals_cache_hit")
        return [VesselCallResponse.model_validate(item) for item in json.loads(cached)]

    now = datetime.now(timezone.utc)
    cutoff = now + timedelta(hours=_UPCOMING_HOURS)

    rows = (
        await db.execute(
            select(VesselCall)
            .where(
                and_(
                    VesselCall.eta >= now,
                    VesselCall.eta <= cutoff,
                    VesselCall.status.in_([VesselStatus.EXPECTED, VesselStatus.AT_ANCHORAGE]),
                )
            )
            .order_by(VesselCall.eta.asc())
        )
    ).scalars().all()

    responses = [VesselCallResponse.model_validate(v) for v in rows]

    # model_dump(mode="json") converts datetime → ISO string so json.dumps works
    await redis.set(
        "pcs:vessels:upcoming",
        json.dumps([r.model_dump(mode="json") for r in responses]),
        ex=_CACHE_UPCOMING_TTL,
    )
    logger.debug("upcoming_arrivals_cache_miss", count=len(responses))
    return responses


async def update_vessel_call(
    db: AsyncSession,
    redis: Redis,
    vessel_call_id: uuid.UUID,
    data: VesselCallUpdate,
) -> VesselCallResponse:
    """Apply a partial update to non-terminal vessel call fields.

    Cannot update a vessel call that has DEPARTED or been CANCELLED.
    Only the provided (non-None) fields are written.
    """
    vessel = await _fetch_or_404(db, vessel_call_id)

    if vessel.status in (VesselStatus.DEPARTED, VesselStatus.CANCELLED):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "error": "vessel_call_closed",
                "message": (
                    f"Vessel call is in '{vessel.status.value}' status and can no longer "
                    f"be updated. "
                    f"لا يمكن تحديث نداء سفينة بعد مغادرتها أو إلغائها"
                ),
                "current_status": vessel.status.value,
            },
        )

    # Validate updated draft against the existing max if draft_arrival changes
    new_draft = data.draft_arrival
    if new_draft is not None and new_draft > vessel.draft_max:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "error": "draft_exceeds_maximum",
                "message": (
                    f"Updated arrival draft ({new_draft} m) exceeds the structural "
                    f"maximum draft on record ({vessel.draft_max} m). "
                    f"الغاطس المحدّث يتجاوز الحد الأقصى المسجل"
                ),
            },
        )

    changes = data.model_dump(exclude_none=True)
    for field, value in changes.items():
        setattr(vessel, field, value)

    await db.flush()
    await db.refresh(vessel)
    await _invalidate_cache(redis, vessel_call_id)

    response = VesselCallResponse.model_validate(vessel)
    logger.info(
        "vessel_call_updated",
        vessel_call_id=str(vessel_call_id),
        fields_changed=list(changes.keys()),
    )
    return response


async def update_vessel_status(
    db: AsyncSession,
    kafka: AIOKafkaProducer,
    redis: Redis,
    vessel_call_id: uuid.UUID,
    update: VesselStatusUpdate,
) -> VesselCallResponse:
    """Execute a validated status transition and publish a Kafka event.

    The transition graph is enforced: e.g., you cannot move directly from
    EXPECTED to BERTHED without going through AT_ANCHORAGE.

    Side effects on timestamps:
    - → AT_ANCHORAGE: sets ``ata`` (Actual Time of Arrival) if not already set
    - → DEPARTED:     sets ``atd`` (Actual Time of Departure)
    """
    vessel = await _fetch_or_404(db, vessel_call_id)
    old_status = vessel.status

    allowed = _TRANSITIONS[old_status]
    if update.status not in allowed:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "error": "invalid_status_transition",
                "message": (
                    f"Cannot transition from '{old_status.value}' to '{update.status.value}'. "
                    f"Valid next states: {sorted(s.value for s in allowed) or ['none — terminal state']}. "
                    f"الانتقال المطلوب غير مسموح به"
                ),
                "current_status": old_status.value,
                "requested_status": update.status.value,
                "valid_transitions": sorted(s.value for s in allowed),
            },
        )

    vessel.status = update.status

    # Capture actual times on physical events
    if update.status == VesselStatus.AT_ANCHORAGE and vessel.ata is None:
        vessel.ata = update.timestamp
    elif update.status == VesselStatus.DEPARTED:
        vessel.atd = update.timestamp

    await db.flush()
    await db.refresh(vessel)

    await _publish(
        kafka,
        "STATUS_CHANGED",
        vessel,
        old_status=old_status.value,
        new_status=update.status.value,
        changed_by=update.changed_by,
        notes=update.notes,
    )
    await _invalidate_cache(redis, vessel_call_id)

    response = VesselCallResponse.model_validate(vessel)
    logger.info(
        "vessel_status_updated",
        vessel_call_id=str(vessel_call_id),
        old_status=old_status.value,
        new_status=update.status.value,
        changed_by=update.changed_by,
    )
    return response


async def cancel_vessel_call(
    db: AsyncSession,
    kafka: AIOKafkaProducer,
    redis: Redis,
    vessel_call_id: uuid.UUID,
    cancelled_by: str,
) -> VesselCallResponse:
    """Cancel a vessel call that has not yet DEPARTED.

    DEPARTED calls are immutable historical records — they cannot be cancelled.
    Already-CANCELLED calls are idempotent (returns the current state).
    """
    vessel = await _fetch_or_404(db, vessel_call_id)

    if vessel.status == VesselStatus.DEPARTED:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "error": "vessel_already_departed",
                "message": (
                    "A vessel that has already departed cannot be cancelled. "
                    "لا يمكن إلغاء سفينة غادرت الميناء بالفعل"
                ),
                "current_status": vessel.status.value,
            },
        )

    if vessel.status == VesselStatus.CANCELLED:
        # Idempotent — just return current state
        return VesselCallResponse.model_validate(vessel)

    vessel.status = VesselStatus.CANCELLED
    await db.flush()
    await db.refresh(vessel)

    await _publish(kafka, "VESSEL_CALL_CANCELLED", vessel, cancelled_by=cancelled_by)
    await _invalidate_cache(redis, vessel_call_id)

    response = VesselCallResponse.model_validate(vessel)
    logger.info(
        "vessel_call_cancelled",
        vessel_call_id=str(vessel_call_id),
        cancelled_by=cancelled_by,
    )
    return response
