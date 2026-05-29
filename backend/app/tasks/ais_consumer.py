"""AIS position polling background task.

Runs as a long-lived asyncio task spawned during FastAPI lifespan startup.
Every AIS_UPDATE_INTERVAL_MINUTES minutes it:

  1. Queries the DB for every vessel call that is EXPECTED or AT_ANCHORAGE.
  2. Calls the AIS provider for current positions of those IMO numbers.
  3. Updates ETA and/or status for any vessel whose AIS data has diverged
     from the PCS record by more than AIS_ETA_DEVIATION_THRESHOLD_MINUTES.
  4. Writes health metadata to Redis so the /health/ready endpoint can
     surface AIS subsystem state without an extra DB round-trip.

Wiring into main.py lifespan
-----------------------------
Add the following lines inside the `async with` block of the lifespan,
**after** Redis and Kafka have been initialised:

    from app.tasks.ais_consumer import start_ais_consumer, stop_ais_consumer

    start_ais_consumer(app)   # spawns the background task
    yield
    await stop_ais_consumer(app)  # cancels it cleanly on shutdown

Health endpoint
---------------
Call `get_ais_health(redis)` from the /health/ready handler to include AIS
state in the readiness response.

Error policy
------------
Any exception inside a poll cycle is caught, logged as a warning, and the
loop sleeps until the next interval.  A single failed AIS poll never
propagates to the application layer or affects API availability.
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone

import structlog
from aiokafka import AIOKafkaProducer
from fastapi import FastAPI
from redis.asyncio import Redis
from sqlalchemy import select

from app.config import settings
from app.database import AsyncSessionLocal
from app.models.vessel import VesselCall, VesselStatus
from app.services.ais_integration import AISIntegrationService

logger = structlog.get_logger("pcs.ais_consumer")

# Redis key that stores the last health snapshot
_HEALTH_KEY = "pcs:ais:health"
_HEALTH_TTL = settings.AIS_UPDATE_INTERVAL_MINUTES * 60 * 3  # expire after 3 missed cycles


# =============================================================================
# Health helpers
# =============================================================================

async def get_ais_health(redis: Redis) -> dict:
    """Return the last AIS poll health snapshot stored in Redis.

    Called from the /health/ready endpoint to surface AIS subsystem state.
    Returns a "never_run" status if no poll has completed yet (e.g. on
    first startup before the first interval has elapsed).
    """
    raw = await redis.get(_HEALTH_KEY)
    if raw is None:
        return {"status": "never_run", "last_update": None, "last_error": None}
    return json.loads(raw)


async def _write_health(
    redis: Redis,
    *,
    status: str,
    vessels_checked: int = 0,
    etas_updated: int = 0,
    error: str | None = None,
) -> None:
    snapshot = {
        "status": status,
        "last_update": datetime.now(timezone.utc).isoformat(),
        "vessels_checked": vessels_checked,
        "etas_updated": etas_updated,
        "last_error": error,
    }
    await redis.set(_HEALTH_KEY, json.dumps(snapshot), ex=_HEALTH_TTL)


# =============================================================================
# Poll cycle
# =============================================================================

async def _poll_once(
    service: AISIntegrationService,
    redis: Redis,
    kafka: AIOKafkaProducer,
) -> tuple[int, int]:
    """Execute one full AIS polling cycle.

    Returns (vessels_checked, etas_updated).
    Raises on unexpected errors — the caller decides whether to propagate.
    """
    # 1. Fetch all open vessel calls
    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(VesselCall).where(
                VesselCall.status.in_([VesselStatus.EXPECTED, VesselStatus.AT_ANCHORAGE])
            )
        )
        active_vessels: list[VesselCall] = list(result.scalars().all())

    if not active_vessels:
        logger.info("ais_poll_no_active_vessels")
        return 0, 0

    imo_numbers = [v.imo_number for v in active_vessels]
    logger.info("ais_poll_start", vessel_count=len(imo_numbers))

    # 2. Fetch AIS positions (rate-limited internally)
    ais_messages = await service.fetch_vessel_positions(imo_numbers)

    # 3. Apply ETA updates — each message gets its own DB transaction
    etas_updated = 0
    for ais_msg in ais_messages:
        try:
            async with AsyncSessionLocal() as db:
                async with db.begin():
                    updated = await service.update_vessel_eta_from_ais(
                        db, redis, kafka, ais_msg
                    )
                    if updated:
                        etas_updated += 1
        except Exception as exc:
            logger.warning(
                "ais_eta_update_failed",
                imo=ais_msg.imo,
                mmsi=ais_msg.mmsi,
                error=str(exc),
            )

    logger.info(
        "ais_poll_complete",
        vessels_checked=len(imo_numbers),
        ais_responses=len(ais_messages),
        etas_updated=etas_updated,
    )
    return len(imo_numbers), etas_updated


# =============================================================================
# Long-running loop
# =============================================================================

async def _consumer_loop(redis: Redis, kafka: AIOKafkaProducer) -> None:
    """Infinite poll loop.  asyncio.CancelledError propagates to stop cleanly."""
    service = AISIntegrationService()
    interval_seconds = settings.AIS_UPDATE_INTERVAL_MINUTES * 60
    logger.info(
        "ais_consumer_started",
        provider=settings.AIS_PROVIDER,
        interval_minutes=settings.AIS_UPDATE_INTERVAL_MINUTES,
        eta_threshold_minutes=settings.AIS_ETA_DEVIATION_THRESHOLD_MINUTES,
    )

    while True:
        try:
            checked, updated = await _poll_once(service, redis, kafka)
            await _write_health(redis, status="ok", vessels_checked=checked, etas_updated=updated)
        except asyncio.CancelledError:
            logger.info("ais_consumer_cancelled")
            raise
        except Exception as exc:
            logger.warning("ais_consumer_poll_error", error=str(exc), exc_info=True)
            await _write_health(redis, status="error", error=str(exc))

        await asyncio.sleep(interval_seconds)


# =============================================================================
# Lifecycle helpers called from main.py lifespan
# =============================================================================

def start_ais_consumer(app: FastAPI) -> None:
    """Spawn the AIS consumer loop as a background asyncio task.

    Must be called after `app.state.redis` and `app.state.kafka_producer`
    have been initialised in the lifespan.
    """
    task = asyncio.create_task(
        _consumer_loop(app.state.redis, app.state.kafka_producer),
        name="ais_consumer",
    )
    app.state.ais_consumer_task = task
    logger.info("ais_consumer_task_created")


async def stop_ais_consumer(app: FastAPI) -> None:
    """Cancel the AIS consumer task and await its clean exit.

    Called during lifespan shutdown — after this returns the event loop
    can be closed safely.
    """
    task: asyncio.Task | None = getattr(app.state, "ais_consumer_task", None)
    if task is None or task.done():
        return

    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass
    logger.info("ais_consumer_stopped")
