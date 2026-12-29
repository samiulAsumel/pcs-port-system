"""Kafka notification consumer — background task.

Consumes three Kafka topics and routes events to NotificationService:

  vessel.arrivals       ETA_UPDATED       → send_vessel_eta_update
                        STATUS_CHANGED    → send_vessel_call_approved (on BERTHED)
  container.releases    STATUS_UPDATED    → send_container_available (on AVAILABLE_FOR_PICKUP)
                        CONTAINER_RELEASED → send_delivery_order
  customs.declarations  STATUS_UPDATED    → send_customs_clearance

Pattern
-------
Mirrors ais_consumer.py exactly:
  - Long-lived asyncio task spawned from the lifespan
  - asyncio.CancelledError propagates cleanly on shutdown
  - Any other exception: log as error, commit offset, continue
  - start_notification_consumer(app) / stop_notification_consumer(app)

Offset strategy
---------------
group_id = "pcs-notifications"
auto_offset_reset = "earliest" — pick up missed events after a restart.
enable_auto_commit = False     — commit explicitly after each message so
                                  a crash mid-batch retries on restart.

At-least-once delivery: a consumer crash between processing and committing
the offset causes the message to be reprocessed.  NotificationService logs
every attempt so duplicate sends are visible in notification_log.

DB access
---------
Each message gets its own AsyncSessionLocal session so a DB error in one
event cannot roll back another.  The session is committed before the Kafka
offset is committed.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import structlog
from aiokafka import AIOKafkaConsumer
from fastapi import FastAPI
from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.config import settings
from app.database import AsyncSessionLocal
from app.models.cargo import CargoItem, CargoManifest
from app.models.container_event import ContainerStatus
from app.models.stakeholder import Stakeholder
from app.models.vessel import VesselCall, VesselStatus
from app.services.notification_service import notification_service

logger = structlog.get_logger("pcs.notification_consumer")

_TOPICS: list[str] = [
    "vessel.arrivals",
    "container.releases",
    "customs.declarations",
]
_GROUP_ID = "pcs-notifications"

# Default pickup validity window: 5 business days from release
_PICKUP_VALIDITY_DAYS = 5

# Health snapshot key in Redis
_HEALTH_KEY = "pcs:notifications:health"
_HEALTH_TTL = 300   # 5 minutes — consumer writes this after each message


# =============================================================================
# Health helpers
# =============================================================================

async def get_notification_health(redis: Redis) -> dict:
    raw = await redis.get(_HEALTH_KEY)
    if raw is None:
        return {"status": "never_run", "last_message": None, "last_error": None}
    return json.loads(raw)


async def _write_health(
    redis: Redis, *, status: str, topic: str = "", event_type: str = "", error: str = ""
) -> None:
    try:
        snapshot = {
            "status":     status,
            "last_update": datetime.now(timezone.utc).isoformat(),
            "last_topic":  topic,
            "last_event":  event_type,
            "last_error":  error or None,
        }
        await redis.set(_HEALTH_KEY, json.dumps(snapshot), ex=_HEALTH_TTL)
    except Exception:
        pass   # health writes are best-effort


# =============================================================================
# DB lookup helpers
# =============================================================================

async def _get_vessel_stakeholder(vessel_call_id: str) -> Optional[tuple[str, str, str]]:
    """Return (email, name, phone) for the shipping agent of a vessel call."""
    try:
        vid = uuid.UUID(vessel_call_id)
    except (ValueError, AttributeError):
        return None

    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(VesselCall)
            .where(VesselCall.id == vid)
            .options(selectinload(VesselCall.shipping_agent))
        )
        vc: Optional[VesselCall] = result.scalar_one_or_none()

    if vc is None or vc.shipping_agent is None:
        return None
    a: Stakeholder = vc.shipping_agent
    return a.email, a.name, a.phone


async def _get_manifest_stakeholder(manifest_id: str) -> Optional[tuple[str, str, str]]:
    """Return (email, name, phone) for the submitting stakeholder of a manifest."""
    try:
        mid = uuid.UUID(manifest_id)
    except (ValueError, AttributeError):
        return None

    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(CargoManifest)
            .where(CargoManifest.id == mid)
            .options(selectinload(CargoManifest.submitted_by_stakeholder))
        )
        manifest: Optional[CargoManifest] = result.scalar_one_or_none()

    if manifest is None or manifest.submitted_by_stakeholder is None:
        return None
    s: Stakeholder = manifest.submitted_by_stakeholder
    return s.email, s.name, s.phone


async def _get_container_info(
    container_number: str,
) -> Optional[tuple[str, str, str, str, str]]:
    """Return (consignee_name, bl_number, manifest_id, agent_email, agent_phone)."""
    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(CargoItem)
            .where(CargoItem.container_number == container_number)
            .options(
                selectinload(CargoItem.manifest).selectinload(
                    CargoManifest.submitted_by_stakeholder
                )
            )
            .order_by(CargoItem.created_at.desc())
            .limit(1)
        )
        item: Optional[CargoItem] = result.scalar_one_or_none()

    if item is None:
        return None
    stakeholder: Optional[Stakeholder] = item.manifest.submitted_by_stakeholder
    if stakeholder is None:
        return None
    return (
        item.consignee_name,
        item.bill_of_lading_number,
        str(item.manifest_id),
        stakeholder.email,
        stakeholder.phone,
    )


# =============================================================================
# Event handlers — one per topic/event_type combination
# =============================================================================

async def _handle_vessel_event(
    event_type: str, payload: dict[str, Any], redis: Redis
) -> None:
    vessel_call_id = payload.get("vessel_call_id") or payload.get("id")

    if event_type == "ETA_UPDATED":
        if not vessel_call_id:
            logger.warning("vessel_eta_event_missing_id", payload=payload)
            return
        contact = await _get_vessel_stakeholder(vessel_call_id)
        if contact is None:
            logger.warning("vessel_stakeholder_not_found", vessel_call_id=vessel_call_id)
            return
        email, name, _phone = contact
        old_eta_raw = payload.get("old_eta") or payload.get("previous_eta")
        new_eta_raw = payload.get("new_eta") or payload.get("eta")
        if not old_eta_raw or not new_eta_raw:
            return
        old_eta = datetime.fromisoformat(old_eta_raw.replace("Z", "+00:00"))
        new_eta = datetime.fromisoformat(new_eta_raw.replace("Z", "+00:00"))

        async with AsyncSessionLocal() as db:
            async with db.begin():
                await notification_service.send_vessel_eta_update(
                    recipient_email=email,
                    recipient_name=name,
                    vessel_name=payload.get("vessel_name", ""),
                    imo_number=payload.get("imo", payload.get("imo_number", "")),
                    voyage_number=payload.get("voyage_number", ""),
                    old_eta=old_eta,
                    new_eta=new_eta,
                    db=db,
                    redis=redis,
                )
        logger.info("vessel_eta_notification_sent", vessel_call_id=vessel_call_id)

    elif event_type == "STATUS_CHANGED":
        new_status = payload.get("new_status") or payload.get("status")
        if new_status not in (VesselStatus.BERTHED.value, "BERTHED"):
            return   # only notify on BERTHED (vessel call approved/arrived)
        if not vessel_call_id:
            return
        contact = await _get_vessel_stakeholder(vessel_call_id)
        if contact is None:
            return
        email, name, _phone = contact

        async with AsyncSessionLocal() as db:
            async with db.begin():
                result = await db.execute(
                    select(VesselCall).where(
                        VesselCall.id == uuid.UUID(vessel_call_id)
                    )
                )
                vc: Optional[VesselCall] = result.scalar_one_or_none()
                if vc is None:
                    return
                await notification_service.send_vessel_call_approved(
                    recipient_email=email,
                    recipient_name=name,
                    vessel_name=vc.vessel_name,
                    voyage_number=vc.voyage_number,
                    berth_assigned=vc.berth_assigned or "TBD",
                    eta=vc.eta,
                    db=db,
                    redis=redis,
                )


async def _handle_container_event(
    event_type: str, payload: dict[str, Any], redis: Redis
) -> None:
    container_number = payload.get("container_number", "")

    if event_type == "STATUS_UPDATED":
        new_status = payload.get("new_status", "")
        if new_status != ContainerStatus.AVAILABLE_FOR_PICKUP.value:
            return   # only notify on this specific transition

        info = await _get_container_info(container_number)
        if info is None:
            logger.warning("container_info_not_found", container=container_number)
            return
        consignee_name, bl_number, _mid, agent_email, agent_phone = info
        valid_until = datetime.now(timezone.utc) + timedelta(days=_PICKUP_VALIDITY_DAYS)

        async with AsyncSessionLocal() as db:
            async with db.begin():
                await notification_service.send_container_available(
                    consignee_name=consignee_name,
                    recipient_email=agent_email,
                    recipient_phone=agent_phone,
                    container_number=container_number,
                    bl_number=bl_number,
                    gate_number=payload.get("location", "Main Gate"),
                    valid_until=valid_until,
                    db=db,
                    redis=redis,
                )
        logger.info("container_available_notification_sent", container=container_number)

    elif event_type == "CONTAINER_RELEASED":
        # Fired by ZATCA service when customs clears — trigger delivery order
        info = await _get_container_info(container_number)
        if info is None:
            return
        consignee_name, bl_number, _mid, agent_email, _phone = info

        async with AsyncSessionLocal() as db:
            async with db.begin():
                await notification_service.send_delivery_order(
                    recipient_email=agent_email,
                    consignee_name=consignee_name,
                    container_number=container_number,
                    bl_number=bl_number,
                    release_date=datetime.now(timezone.utc),
                    db=db,
                    redis=redis,
                )
        logger.info("delivery_order_sent", container=container_number)


async def _handle_customs_event(
    event_type: str, payload: dict[str, Any], redis: Redis
) -> None:
    if event_type != "STATUS_UPDATED":
        return

    new_status = payload.get("new_status") or payload.get("customs_status", "")
    if new_status not in ("CLEARED", "HELD", "INSPECTION"):
        return

    manifest_id = payload.get("manifest_id", "")
    contact = await _get_manifest_stakeholder(manifest_id)
    if contact is None:
        logger.warning(
            "customs_manifest_stakeholder_not_found", manifest_id=manifest_id
        )
        return
    email, name, phone = contact

    # The customs event doesn't carry per-container info — it's manifest-level.
    # We use the manifest_number as a proxy for container_number in the template.
    container_number = payload.get("container_number") or payload.get("manifest_number", "")
    bl_number = payload.get("bill_of_lading_number") or payload.get("manifest_number", "")

    async with AsyncSessionLocal() as db:
        async with db.begin():
            await notification_service.send_customs_clearance(
                recipient_email=email,
                recipient_name=name,
                recipient_phone=phone,
                container_number=container_number,
                bl_number=bl_number,
                customs_status=new_status,
                zatca_reference=payload.get("zatca_reference", ""),
                duties_sar=payload.get("duties_assessed_sar"),
                inspection_location=payload.get("inspection_location"),
                hold_reason=None,
                db=db,
                redis=redis,
            )
    logger.info(
        "customs_notification_sent", manifest_id=manifest_id, status=new_status
    )


# =============================================================================
# Dispatcher
# =============================================================================

async def _dispatch(
    topic: str,
    payload: dict[str, Any],
    redis: Redis,
) -> None:
    """Route one Kafka message to the correct handler."""
    event_type = payload.get("event_type", "")
    log = logger.bind(topic=topic, event_type=event_type)

    try:
        if topic == "vessel.arrivals":
            await _handle_vessel_event(event_type, payload, redis)
        elif topic == "container.releases":
            await _handle_container_event(event_type, payload, redis)
        elif topic == "customs.declarations":
            await _handle_customs_event(event_type, payload, redis)
        else:
            log.debug("notification_consumer_unknown_topic")
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        log.error("notification_dispatch_error", error=str(exc), exc_info=True)
        # Do NOT re-raise: offset will be committed so we don't loop forever
        # on a malformed message.


# =============================================================================
# Consumer loop
# =============================================================================

async def _consumer_loop(redis: Redis) -> None:
    """Long-running Kafka consumer.  CancelledError propagates for clean shutdown."""
    logger.info(
        "notification_consumer_starting",
        topics=_TOPICS,
        group_id=_GROUP_ID,
    )

    consumer = AIOKafkaConsumer(
        *_TOPICS,
        bootstrap_servers=settings.kafka_brokers_list,
        group_id=_GROUP_ID,
        security_protocol=settings.KAFKA_SECURITY_PROTOCOL,
        sasl_mechanism=settings.KAFKA_SASL_MECHANISM,
        sasl_plain_username=settings.KAFKA_USERNAME,
        sasl_plain_password=settings.KAFKA_PASSWORD,
        auto_offset_reset="earliest",
        enable_auto_commit=False,
    )

    await consumer.start()
    logger.info("notification_consumer_started")

    try:
        async for msg in consumer:
            try:
                payload: dict = json.loads(msg.value.decode("utf-8"))
            except (json.JSONDecodeError, UnicodeDecodeError) as exc:
                logger.warning(
                    "notification_consumer_bad_message",
                    topic=msg.topic, error=str(exc),
                )
                await consumer.commit()
                continue

            await _dispatch(msg.topic, payload, redis)
            await consumer.commit()

            await _write_health(
                redis,
                status="ok",
                topic=msg.topic,
                event_type=payload.get("event_type", ""),
            )

    except asyncio.CancelledError:
        logger.info("notification_consumer_cancelled")
        raise
    except Exception as exc:
        logger.error("notification_consumer_fatal", error=str(exc), exc_info=True)
        await _write_health(redis, status="error", error=str(exc))
        raise
    finally:
        await consumer.stop()
        logger.info("notification_consumer_stopped")


# =============================================================================
# Lifecycle helpers — called from main.py lifespan
# =============================================================================

def start_notification_consumer(app: FastAPI) -> None:
    """Spawn the notification consumer as a background asyncio task.

    Must be called after ``app.state.redis`` has been initialised in
    the lifespan.  The Kafka consumer creates its own connection.
    """
    task = asyncio.create_task(
        _consumer_loop(app.state.redis),
        name="notification_consumer",
    )
    app.state.notification_consumer_task = task
    logger.info("notification_consumer_task_created")


async def stop_notification_consumer(app: FastAPI) -> None:
    """Cancel the notification consumer task and await its clean exit."""
    task: asyncio.Task | None = getattr(
        app.state, "notification_consumer_task", None
    )
    if task is None or task.done():
        return
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass
    logger.info("notification_consumer_task_stopped")
