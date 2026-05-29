"""AIS (Automatic Identification System) vessel tracking integration.

Commercial vessels broadcast GPS position, speed, heading, and voyage data
every 2–10 seconds via VHF radio.  Coastal receivers and satellite networks
collect these broadcasts; AIS data providers expose them via REST APIs.

This service connects PCS to such a provider (default: MarineTraffic) to:
  1. Fetch current positions for all active vessel calls.
  2. Update ETAs in PostgreSQL when the AIS feed reports a significant change.
  3. Map raw AIS navigation-status codes to PCS vessel statuses.

AIS ETA format note
-------------------
AIS transponders broadcast ETA as "MM-DD HH:MM" with **no year**.  We infer
the year by finding the next future occurrence of that date: if the parsed
date is more than 24 hours in the past we add one year.  This correctly
handles the December → January year-rollover boundary.

Adding a new provider
---------------------
Implement `_parse_<provider>_response(raw: list | dict) -> list[AISMessage]`
and add a branch in `_build_url` / `fetch_vessel_positions`.  No other
changes required.
"""

from __future__ import annotations

import asyncio
import json
import math
from datetime import datetime, timedelta, timezone
from typing import Optional

import httpx
import structlog
from aiokafka import AIOKafkaProducer
from pydantic import BaseModel, Field
from redis.asyncio import Redis
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import AISProvider, settings
from app.models.vessel import VesselCall, VesselStatus

logger = structlog.get_logger(__name__)

# ─── Port reference coordinates ───────────────────────────────────────────────
# King Abdulaziz Port, Dammam (SADMM)
_PORT_LAT: float = 26.4028
_PORT_LON: float = 50.1101

# Vessels within this radius are considered "approaching" even if underway
_CLOSE_APPROACH_NM: float = 50.0

# Redis cache key for the per-vessel AIS position (TTL: 20 minutes)
_AIS_POSITION_TTL = 20 * 60

# Kafka topic — same as vessel_service.py
_KAFKA_TOPIC = "vessel.arrivals"

# MarineTraffic base URL
_MT_BASE_URL = "https://services.marinetraffic.com/api/getvessel/v:3"

# AISHub base URL
_AISHUB_BASE_URL = "https://data.aishub.net/ws.php"


# =============================================================================
# Data model
# =============================================================================

class AISMessage(BaseModel):
    """Normalised AIS position report from any provider."""

    mmsi: str = Field(..., description="Maritime Mobile Service Identity (9 digits)")
    imo: Optional[str] = Field(None, description="IMO vessel number (7 digits); may be absent")
    vessel_name: str
    latitude: float = Field(..., ge=-90.0,  le=90.0)
    longitude: float = Field(..., ge=-180.0, le=180.0)
    speed_over_ground: float = Field(..., ge=0.0, description="SOG in knots")
    course_over_ground: float = Field(..., ge=0.0, lt=360.0, description="COG in degrees")
    # 511 is the AIS sentinel value for "heading not available"
    heading: int = Field(..., ge=0, le=511, description="True heading in degrees; 511 = N/A")
    # ITU-R M.1371 navigation status code (0–15)
    navigation_status: int = Field(..., ge=0, le=15)
    # Raw AIS format, e.g. "05-29 14:00" or "05/29 14:00" — no year field in AIS spec
    eta_raw: Optional[str] = None
    timestamp: datetime = Field(..., description="UTC timestamp of the AIS position fix")


# =============================================================================
# Internal helpers
# =============================================================================

def _haversine_nm(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance between two points in nautical miles."""
    R = 3440.065  # Earth mean radius in nm
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lam = math.radians(lon2 - lon1)
    a = math.sin(d_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lam / 2) ** 2
    return 2.0 * R * math.asin(math.sqrt(a))


def _parse_ais_eta(eta_raw: str, _now: Optional[datetime] = None) -> Optional[datetime]:
    """Convert AIS ETA "MM-DD HH:MM" (or "MM/DD HH:MM") to a UTC datetime.

    Year inference rule: use the current year; if the result is more than
    24 hours in the past, increment the year by one.  This handles year-
    rollover (e.g. Dec 31 feed giving a Jan 5 ETA) without ambiguity.

    Returns None if the raw string is absent, malformed, or carries AIS
    "not available" sentinel values (month=0, hour=24, minute=60).
    """
    if not eta_raw:
        return None

    now = _now or datetime.now(timezone.utc)

    # Normalise separator and strip optional " UTC" / "UTC" suffix
    cleaned = eta_raw.strip().upper().removesuffix("UTC").strip().replace("/", "-")

    try:
        date_part, time_part = cleaned.split(" ", 1)
        month_s, day_s = date_part.split("-", 1)
        hour_s, minute_s = time_part.split(":", 1)
        month, day, hour, minute = int(month_s), int(day_s), int(hour_s), int(minute_s)
    except (ValueError, AttributeError):
        logger.debug("ais_eta_parse_error", eta_raw=eta_raw)
        return None

    # AIS "not available" sentinels
    if month == 0 or day == 0 or hour == 24 or minute == 60:
        return None

    try:
        candidate = datetime(now.year, month, day, hour, minute, tzinfo=timezone.utc)
    except ValueError:
        logger.debug("ais_eta_invalid_date", eta_raw=eta_raw)
        return None

    # If the date has passed (>24 h ago), the ETA refers to next year
    if candidate < now - timedelta(hours=24):
        try:
            candidate = candidate.replace(year=now.year + 1)
        except ValueError:
            return None  # shouldn't happen with valid month/day

    return candidate


def _cache_key_position(imo: str) -> str:
    return f"pcs:ais:position:{imo}"


def _vessel_cache_key(vessel_call_id: object) -> str:
    return f"pcs:vessel:{vessel_call_id}"


# =============================================================================
# Provider response parsers
# =============================================================================

def _parse_marinetraffic_response(raw: dict | list) -> list[AISMessage]:
    """Parse MarineTraffic v3 getvessel JSON into AISMessage objects.

    MarineTraffic returns either:
      {"DATA": [...rows...]}          — standard response
      [[header_row], [data_row...]]   — columnar CSV-as-JSON format

    Both formats are handled here.
    """
    messages: list[AISMessage] = []

    # Unwrap {"DATA": [...]} envelope
    if isinstance(raw, dict):
        rows: list = raw.get("DATA", raw.get("data", []))
    else:
        rows = raw

    if not rows:
        return messages

    # Columnar format: first element is a list of column names
    if rows and isinstance(rows[0], list):
        headers = [h.upper() for h in rows[0]]
        rows = [dict(zip(headers, row)) for row in rows[1:]]

    for row in rows:
        if not isinstance(row, dict):
            continue
        try:
            speed_raw = float(row.get("SPEED", 0) or 0)
            # Some MT API versions return speed × 10 (tenths of knots)
            sog = speed_raw / 10.0 if speed_raw > 102.3 else speed_raw

            ts_raw: str = row.get("TIMESTAMP", "") or ""
            # "2026-05-29 06:00:00 UTC" → strip optional " UTC"
            ts_clean = ts_raw.removesuffix(" UTC").strip()
            timestamp = datetime.fromisoformat(ts_clean).replace(tzinfo=timezone.utc)

            cog = float(row.get("COURSE", 0) or 0) % 360.0

            messages.append(AISMessage(
                mmsi=str(row.get("MMSI", "") or ""),
                imo=str(row["IMO"]).zfill(7) if row.get("IMO") else None,
                vessel_name=str(row.get("SHIPNAME", "") or "").strip(),
                latitude=float(row.get("LAT", 0)),
                longitude=float(row.get("LON", 0)),
                speed_over_ground=sog,
                course_over_ground=cog,
                heading=int(row.get("HEADING", 511) or 511),
                navigation_status=int(row.get("STATUS", 15) or 15),
                eta_raw=str(row["ETA"]) if row.get("ETA") else None,
                timestamp=timestamp,
            ))
        except (KeyError, ValueError, TypeError) as exc:
            logger.warning("ais_parse_row_failed", provider="MARINETRAFFIC", error=str(exc), row=row)
            continue

    return messages


def _parse_aishub_response(raw: list) -> list[AISMessage]:
    """Parse AISHub JSON response.

    AISHub wraps the data as [[metadata_obj], [vessel_obj, ...]].
    Speed is in tenths of knots; course in tenths of degrees.
    """
    messages: list[AISMessage] = []

    if not raw or len(raw) < 2:
        return messages

    vessels = raw[1] if isinstance(raw[1], list) else []
    for row in vessels:
        if not isinstance(row, dict):
            continue
        try:
            sog = float(row.get("SPEED", 0) or 0) / 10.0
            cog = (float(row.get("COURSE", 0) or 0) / 10.0) % 360.0

            ts_unix = row.get("TIME")
            timestamp = (
                datetime.fromtimestamp(int(ts_unix), tz=timezone.utc)
                if ts_unix
                else datetime.now(timezone.utc)
            )
            messages.append(AISMessage(
                mmsi=str(row.get("MMSI", "") or ""),
                imo=str(row["IMO"]).zfill(7) if row.get("IMO") else None,
                vessel_name=str(row.get("NAME", "") or "").strip(),
                latitude=float(row.get("LATITUDE", 0)),
                longitude=float(row.get("LONGITUDE", 0)),
                speed_over_ground=sog,
                course_over_ground=cog,
                heading=int(row.get("HEADING", 511) or 511),
                navigation_status=int(row.get("NAVSTAT", 15) or 15),
                eta_raw=str(row["ETA"]) if row.get("ETA") else None,
                timestamp=timestamp,
            ))
        except (KeyError, ValueError, TypeError) as exc:
            logger.warning("ais_parse_row_failed", provider="AISHUB", error=str(exc))
            continue

    return messages


# =============================================================================
# Service
# =============================================================================

class AISIntegrationService:
    """Fetches real-time vessel positions and applies ETA/status updates.

    One instance is created by the background consumer task; it is not
    wired into FastAPI's dependency injection because it is not request-
    scoped.

    Rate limiting
    -------------
    MarineTraffic free tier: 50 requests/minute.
    We pace calls with a per-instance asyncio.Semaphore(10) and a 1.5-second
    inter-request sleep, giving ~40 req/min — safely under the quota.
    """

    def __init__(self) -> None:
        self._sem = asyncio.Semaphore(10)

    # ── Public interface ──────────────────────────────────────────────────────

    async def fetch_vessel_positions(self, imo_numbers: list[str]) -> list[AISMessage]:
        """Fetch current AIS positions for a list of IMO numbers.

        Issues one HTTP request per IMO (providers don't reliably support
        batch IMO queries).  Requests are rate-limited via the semaphore.
        Vessels that return no data are silently skipped.
        """
        if not imo_numbers:
            return []

        provider = settings.AIS_PROVIDER
        tasks = [self._fetch_one(imo, provider) for imo in imo_numbers]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        messages: list[AISMessage] = []
        for imo, result in zip(imo_numbers, results):
            if isinstance(result, Exception):
                logger.warning("ais_fetch_failed", imo=imo, error=str(result))
            elif result:
                messages.extend(result)

        logger.info("ais_fetch_complete", requested=len(imo_numbers), received=len(messages))
        return messages

    async def update_vessel_eta_from_ais(
        self,
        db: AsyncSession,
        redis: Redis,
        kafka: AIOKafkaProducer,
        ais_msg: AISMessage,
    ) -> bool:
        """Apply an AIS ETA to the matching active vessel call in PCS.

        Returns True if the ETA was updated, False otherwise.

        Steps:
        1. Find the next active vessel call (EXPECTED or AT_ANCHORAGE) for
           the AIS message's IMO number.
        2. Parse the AIS ETA.
        3. If the deviation from the stored PCS ETA exceeds the configured
           threshold, commit the update, invalidate the Redis cache, and
           publish an ETA_UPDATED event to Kafka.
        """
        if not ais_msg.imo:
            return False

        log = logger.bind(imo=ais_msg.imo, mmsi=ais_msg.mmsi)

        # Find the next scheduled arrival that is still open
        result = await db.execute(
            select(VesselCall)
            .where(
                and_(
                    VesselCall.imo_number == ais_msg.imo,
                    VesselCall.status.in_([VesselStatus.EXPECTED, VesselStatus.AT_ANCHORAGE]),
                )
            )
            .order_by(VesselCall.eta.asc())
            .limit(1)
        )
        vessel = result.scalar_one_or_none()
        if vessel is None:
            log.debug("ais_eta_no_active_call")
            return False

        ais_eta = _parse_ais_eta(ais_msg.eta_raw)
        if ais_eta is None:
            log.debug("ais_eta_not_available", eta_raw=ais_msg.eta_raw)
            return False

        deviation_minutes = abs((ais_eta - vessel.eta).total_seconds()) / 60.0
        threshold = settings.AIS_ETA_DEVIATION_THRESHOLD_MINUTES

        if deviation_minutes < threshold:
            log.debug(
                "ais_eta_within_threshold",
                deviation_minutes=round(deviation_minutes, 1),
                threshold=threshold,
            )
            return False

        old_eta = vessel.eta
        vessel.eta = ais_eta
        await db.flush()
        await db.refresh(vessel)

        # Invalidate Redis caches
        await redis.delete(
            _vessel_cache_key(vessel.id),
            "pcs:vessels:upcoming",
        )

        # Cache the latest AIS position for this vessel
        await redis.set(
            _cache_key_position(ais_msg.imo),
            ais_msg.model_dump_json(),
            ex=_AIS_POSITION_TTL,
        )

        # Publish to Kafka — non-fatal if it fails
        await _publish_eta_updated(kafka, vessel, old_eta, ais_eta, ais_msg)

        log.info(
            "ais_eta_updated",
            vessel_call_id=str(vessel.id),
            vessel_name=vessel.vessel_name,
            old_eta=old_eta.isoformat(),
            new_eta=ais_eta.isoformat(),
            deviation_minutes=round(deviation_minutes, 1),
            source="AIS",
        )
        return True

    async def match_navigation_status(self, ais_msg: AISMessage) -> Optional[VesselStatus]:
        """Convert an AIS navigation status code to a PCS VesselStatus.

        AIS nav status codes (ITU-R M.1371):
          0  Under way using engine
          1  At anchor
          2  Not under command
          3  Restricted manoeuvrability
          4  Constrained by her draught
          5  Moored
          6  Aground
          7  Engaged in fishing
          8  Under way sailing
          15 Not defined / default

        Returns None for statuses that don't map to a PCS state change
        (e.g., fishing vessels, restricted manoeuvrability).
        """
        match ais_msg.navigation_status:
            case 0 | 8:  # underway (engine or sail)
                distance_nm = _haversine_nm(
                    ais_msg.latitude, ais_msg.longitude, _PORT_LAT, _PORT_LON
                )
                return (
                    VesselStatus.AT_ANCHORAGE
                    if distance_nm <= _CLOSE_APPROACH_NM
                    else VesselStatus.EXPECTED
                )
            case 1:  # at anchor
                return VesselStatus.AT_ANCHORAGE
            case 5:  # moored
                return VesselStatus.BERTHED
            case _:
                return None

    # ── Private helpers ───────────────────────────────────────────────────────

    async def _fetch_one(
        self, imo: str, provider: AISProvider
    ) -> list[AISMessage]:
        """Issue a single rate-limited HTTP request for one IMO number."""
        async with self._sem:
            try:
                async with httpx.AsyncClient(timeout=30.0) as client:
                    if provider == AISProvider.MARINETRAFFIC:
                        return await self._fetch_marinetraffic(client, imo)
                    elif provider == AISProvider.AISHUB:
                        return await self._fetch_aishub(client, imo)
                    else:
                        logger.warning("ais_provider_not_implemented", provider=provider)
                        return []
            finally:
                # Pace requests to stay under the provider's rate limit
                await asyncio.sleep(1.5)

    async def _fetch_marinetraffic(
        self, client: httpx.AsyncClient, imo: str
    ) -> list[AISMessage]:
        url = f"{_MT_BASE_URL}/{settings.AIS_API_KEY}"
        params = {
            "v": "3",
            "imo": imo,
            "timespan": "1440",   # look back up to 24 h
            "msgtype": "extended",
            "protocol": "json",
        }
        response = await client.get(url, params=params)
        response.raise_for_status()
        return _parse_marinetraffic_response(response.json())

    async def _fetch_aishub(
        self, client: httpx.AsyncClient, imo: str
    ) -> list[AISMessage]:
        params = {
            "username": settings.AIS_API_KEY,
            "format": "1",
            "output": "json",
            "compress": "0",
            "imo": imo,
        }
        response = await client.get(_AISHUB_BASE_URL, params=params)
        response.raise_for_status()
        return _parse_aishub_response(response.json())


# =============================================================================
# Kafka publisher (non-fatal — mirrors vessel_service._publish pattern)
# =============================================================================

async def _publish_eta_updated(
    kafka: AIOKafkaProducer,
    vessel: VesselCall,
    old_eta: datetime,
    new_eta: datetime,
    ais_msg: AISMessage,
) -> None:
    event = {
        "event_type": "ETA_UPDATED",
        "event_time": datetime.now(timezone.utc).isoformat(),
        "vessel_call_id": str(vessel.id),
        "imo_number": vessel.imo_number,
        "vessel_name": vessel.vessel_name,
        "status": vessel.status.value,
        "old_eta": old_eta.isoformat(),
        "new_eta": new_eta.isoformat(),
        "deviation_minutes": round(abs((new_eta - old_eta).total_seconds()) / 60.0, 1),
        "source": "AIS",
        "ais_position": {
            "latitude": ais_msg.latitude,
            "longitude": ais_msg.longitude,
            "speed_over_ground": ais_msg.speed_over_ground,
            "navigation_status": ais_msg.navigation_status,
        },
    }
    try:
        await kafka.send(
            _KAFKA_TOPIC,
            key=vessel.imo_number.encode("utf-8"),
            value=json.dumps(event, default=str).encode("utf-8"),
        )
    except Exception as exc:
        logger.error(
            "ais_kafka_publish_failed",
            vessel_call_id=str(vessel.id),
            error=str(exc),
        )
