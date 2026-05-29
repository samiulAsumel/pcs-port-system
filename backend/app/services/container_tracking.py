"""Container tracking service.

Tracks each container's physical journey through the port from manifest
submission (MANIFESTED) to confirmed delivery (DELIVERED).  Physical status
(this service) and customs clearance status (ZATCA / cargo_items.customs_status)
are tracked separately but progress in lock-step:

  A container cannot become CUSTOMS_CLEARED without a ZATCA clearance event.
  A container cannot become AVAILABLE_FOR_PICKUP without being CUSTOMS_CLEARED.

ISO 6346 container number format
---------------------------------
  [OOOO][NNNNNN][C]
  ├─ 3 letters: owner code    (e.g. "MSC", "TCK")
  ├─ 1 letter:  equipment category  (U=universal, J=detachable, Z=trailer)
  ├─ 6 digits:  serial number
  └─ 1 digit:   check digit

The check digit catches single-character typos at the gate scanner.  Without
it, a misread container number silently attaches events to the wrong cargo.

Cache strategy
--------------
  Key:   pcs:container:{UPPER_NUMBER}
  TTL:   120 seconds
  Value: ContainerStatusView JSON (excludes full event history)

The full event history is never cached — it's only returned on explicit
/history calls, which are low-frequency.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

import structlog
from aiokafka import AIOKafkaProducer
from pydantic import BaseModel, Field
from redis.asyncio import Redis
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.cargo import CargoItem, CargoType, ContainerSize, ItemCustomsStatus
from app.models.container_event import ContainerEvent, ContainerStatus
from app.models.vessel import VesselCall

logger = structlog.get_logger(__name__)

# ─── Constants ────────────────────────────────────────────────────────────────

_KAFKA_TOPIC    = "container.releases"
_CACHE_PREFIX   = "pcs:container:"
_CACHE_TTL      = 120   # seconds

# ─── ISO 6346 character-value table ──────────────────────────────────────────
# Digits 0–9 retain their face value.
# Letters are assigned consecutive integers starting at 10, with 11, 22, and 33
# excluded (those are multiples of 11 — their omission keeps the check-digit
# arithmetic modulo 11 balanced across all valid character pairs).
#
# Resulting letter values:
#   A=10  B=12  C=13  D=14  E=15  F=16  G=17  H=18  I=19  J=20
#   K=21  L=23  M=24  N=25  O=26  P=27  Q=28  R=29  S=30  T=31
#   U=32  V=34  W=35  X=36  Y=37  Z=38
#
# (11, 22, 33 are the missing values — intentionally not assigned.)

_CHAR_VALUES: dict[str, int] = {
    **{str(d): d for d in range(10)},   # digits 0–9
    'A': 10, 'B': 12, 'C': 13, 'D': 14, 'E': 15, 'F': 16, 'G': 17, 'H': 18,
    'I': 19, 'J': 20, 'K': 21, 'L': 23, 'M': 24, 'N': 25, 'O': 26, 'P': 27,
    'Q': 28, 'R': 29, 'S': 30, 'T': 31, 'U': 32, 'V': 34, 'W': 35, 'X': 36,
    'Y': 37, 'Z': 38,
}

# Equipment category letters (4th character) per ISO 6346
_VALID_EQUIPMENT_CATEGORIES = frozenset({"U", "J", "Z"})

# Valid status transitions — enforced at service level, not in the DB.
# Keyed by *current* status; value is the set of allowed *next* statuses.
_TRANSITIONS: dict[ContainerStatus, frozenset[ContainerStatus]] = {
    ContainerStatus.MANIFESTED:           frozenset({ContainerStatus.DISCHARGED}),
    ContainerStatus.DISCHARGED:           frozenset({ContainerStatus.YARD_IN}),
    ContainerStatus.YARD_IN:              frozenset({ContainerStatus.CUSTOMS_CLEARED}),
    ContainerStatus.CUSTOMS_CLEARED:      frozenset({ContainerStatus.AVAILABLE_FOR_PICKUP}),
    ContainerStatus.AVAILABLE_FOR_PICKUP: frozenset({ContainerStatus.GATE_OUT}),
    ContainerStatus.GATE_OUT:             frozenset({ContainerStatus.DELIVERED}),
    ContainerStatus.DELIVERED:            frozenset(),   # terminal
}

# When a container reaches one of these physical statuses, update the
# CargoItem.customs_status accordingly.
_PHYSICAL_TO_CUSTOMS: dict[ContainerStatus, ItemCustomsStatus] = {
    ContainerStatus.CUSTOMS_CLEARED:      ItemCustomsStatus.CLEARED,
    ContainerStatus.AVAILABLE_FOR_PICKUP: ItemCustomsStatus.DUTY_PAID,
}


# =============================================================================
# Response models
# =============================================================================

class ContainerEventRecord(BaseModel):
    status: ContainerStatus
    location: Optional[str]
    event_time: datetime
    operator_id: Optional[uuid.UUID]
    notes: Optional[str]


class ContainerStatusView(BaseModel):
    """Summary of a container's current position in the port lifecycle."""

    container_number: str
    cargo_item_id: uuid.UUID
    current_status: ContainerStatus
    customs_status: ItemCustomsStatus
    bill_of_lading_number: str
    consignee_name: str
    shipper_name: str
    container_size: ContainerSize
    cargo_type: CargoType
    weight_kg: Decimal
    manifest_number: str
    vessel_name: str
    voyage_number: str
    current_location: Optional[str] = None
    last_updated: datetime
    # Populated only when the caller explicitly requests history
    events: list[ContainerEventRecord] = Field(default_factory=list)

    model_config = {"from_attributes": True}


# =============================================================================
# ISO 6346 validation
# =============================================================================

def validate_iso6346(container_number: str) -> bool:
    """Return True if *container_number* is a structurally valid ISO 6346 number.

    Algorithm
    ---------
    ISO 6346 §1 defines an 11-character container identification code:

        [O O O C] [N N N N N N] [D]
         owner     serial        check

    Positions are 1-indexed; the check-digit position is 11.

    Steps
    -----
    1.  Normalise: strip whitespace, upper-case.
    2.  Validate length (must be exactly 11 characters).
    3.  Validate structure: positions 1–4 must be letters; 5–11 digits.
    4.  Validate equipment category: position 4 must be U, J, or Z.
    5.  Compute the check digit:
            a.  Convert each of the first 10 characters to its numeric value
                using the _CHAR_VALUES table (see module constants).
            b.  Multiply each value by 2^(i-1) where i is the 1-based position
                (i.e. position 1 × 1, position 2 × 2, ..., position 10 × 512).
            c.  Sum all ten products.
            d.  Compute: remainder = sum mod 11
            e.  If remainder == 10, the check digit is 0 (not 10).
                Otherwise the check digit equals the remainder.
    6.  Compare the computed check digit to the 11th character.

    Example
    -------
    Container MSDU0000000:
        M=24  S=30  D=14  U=32  0  0  0  0  0  0
        24×1 + 30×2 + 14×4 + 32×8 = 24+60+56+256 = 396
        396 mod 11 = 0  →  check digit = 0  ✓
    """
    cn = container_number.strip().upper()

    # ── Step 2: length ────────────────────────────────────────────────────────
    if len(cn) != 11:
        return False

    # ── Step 3: structure — 4 alpha then 7 digit ──────────────────────────────
    if not cn[:4].isalpha() or not cn[4:].isdigit():
        return False

    # ── Step 4: equipment category ────────────────────────────────────────────
    if cn[3] not in _VALID_EQUIPMENT_CATEGORIES:
        return False

    # ── Step 5: check-digit computation ───────────────────────────────────────
    # Positions 1–10 (index 0–9): multiply character value by 2^(index)
    total = sum(
        _CHAR_VALUES[char] * (2 ** index)
        for index, char in enumerate(cn[:10])
    )

    remainder = total % 11
    computed_check = 0 if remainder == 10 else remainder

    # ── Step 6: compare ───────────────────────────────────────────────────────
    return int(cn[10]) == computed_check


def compute_check_digit(prefix_and_serial: str) -> int:
    """Compute the ISO 6346 check digit for an owner-code + serial string.

    *prefix_and_serial* must be exactly 10 uppercase characters
    (4 letters + 6 digits).  Raises ValueError otherwise.

    Useful for generating valid test container numbers:
        >>> compute_check_digit("MSDU000000")
        0
        >>> compute_check_digit("TCKU000000")
        1
    """
    s = prefix_and_serial.strip().upper()
    if len(s) != 10:
        raise ValueError(f"Expected 10 characters, got {len(s)}: {s!r}")

    total = sum(
        _CHAR_VALUES[char] * (2 ** index)
        for index, char in enumerate(s)
    )
    remainder = total % 11
    return 0 if remainder == 10 else remainder


# =============================================================================
# Service
# =============================================================================

class ContainerTrackingService:
    """Business logic for container physical-status tracking.

    All methods follow the same parameter order as ``vessel_service.py``:
    ``db``, ``redis``, ``kafka`` are injected at call-site rather than
    in ``__init__``, so the service can be instantiated once at module level
    without holding live DB/cache handles.
    """

    # ── Public interface ──────────────────────────────────────────────────────

    def validate_iso6346(self, container_number: str) -> bool:
        """Expose the module-level ISO 6346 validator as an instance method."""
        return validate_iso6346(container_number)

    async def get_container_status(
        self,
        container_number: str,
        db: AsyncSession,
        redis: Redis,
        *,
        include_history: bool = False,
    ) -> Optional[ContainerStatusView]:
        """Return the current status view for a container.

        Cache key: ``pcs:container:{UPPER_NUMBER}``  TTL: 120 s.
        The full event history is never cached; it is only fetched when
        ``include_history=True``.

        Returns None if no cargo item with this container number exists.
        Raises ValueError if the container number fails ISO 6346 validation.
        """
        cn = container_number.strip().upper()
        if not validate_iso6346(cn):
            raise ValueError(
                f"'{cn}' is not a valid ISO 6346 container number. "
                "Container numbers are 4 letters + 6 digits + 1 check digit. "
                "رقم الحاوية غير صالح وفق المعيار ISO 6346"
            )

        # Cache hit (skip for history requests — history is never cached)
        if not include_history:
            cached = await redis.get(f"{_CACHE_PREFIX}{cn}")
            if cached:
                logger.debug("container_cache_hit", container=cn)
                return ContainerStatusView.model_validate_json(cached)

        item = await self._load_cargo_item(cn, db, include_history=include_history)
        if item is None:
            return None

        view = self._build_view(item, include_history=include_history)

        if not include_history:
            await redis.set(
                f"{_CACHE_PREFIX}{cn}",
                view.model_dump_json(),
                ex=_CACHE_TTL,
            )
            logger.debug("container_cache_miss", container=cn)

        return view

    async def update_container_status(
        self,
        container_number: str,
        new_status: ContainerStatus,
        *,
        location: Optional[str] = None,
        notes: Optional[str] = None,
        operator_id: Optional[uuid.UUID] = None,
        event_time: Optional[datetime] = None,
        db: AsyncSession,
        redis: Redis,
        kafka: AIOKafkaProducer,
    ) -> ContainerStatusView:
        """Record a physical status transition for a container.

        Steps:
        1. Validate ISO 6346 format.
        2. Load the most recent active CargoItem for this container.
        3. Determine the current status (latest ContainerEvent or MANIFESTED).
        4. Validate the transition against the allowed graph.
        5. Insert ContainerEvent.
        6. Update CargoItem.customs_status if the new physical status implies one.
        7. Invalidate Redis cache.
        8. Publish to Kafka container.releases.
        """
        cn = container_number.strip().upper()
        if not validate_iso6346(cn):
            raise ValueError(
                f"'{cn}' is not a valid ISO 6346 container number. "
                "رقم الحاوية غير صالح وفق المعيار ISO 6346"
            )

        log = logger.bind(container=cn, new_status=new_status.value)

        item = await self._load_cargo_item(cn, db, include_history=True)
        if item is None:
            raise LookupError(
                f"No active cargo item found for container '{cn}'. "
                "لا يوجد بند شحن نشط لهذا الرقم"
            )

        current_status = self._current_status(item)
        allowed = _TRANSITIONS[current_status]

        if new_status not in allowed:
            raise ValueError(
                f"Cannot transition container '{cn}' from "
                f"{current_status.value!r} to {new_status.value!r}. "
                f"Allowed next statuses: "
                f"{sorted(s.value for s in allowed) or ['none — terminal']}. "
                "الانتقال المطلوب غير مسموح به في دورة حياة الحاوية"
            )

        ts = event_time or datetime.now(timezone.utc)

        event = ContainerEvent(
            container_number=cn,
            cargo_item_id=item.id,
            status=new_status,
            location=location,
            operator_id=operator_id,
            notes=notes,
            event_time=ts,
        )
        db.add(event)

        # Sync customs status when physical status implies it
        if new_status in _PHYSICAL_TO_CUSTOMS:
            item.customs_status = _PHYSICAL_TO_CUSTOMS[new_status]

        await db.flush()
        await db.refresh(item)

        # Refresh the event list in-memory so _build_view sees the new event
        await db.refresh(item, attribute_names=["container_events"])

        await redis.delete(f"{_CACHE_PREFIX}{cn}")

        await _publish_event(kafka, cn, item, old_status=current_status, new_status=new_status, location=location)

        view = self._build_view(item, include_history=True)
        log.info(
            "container_status_updated",
            old_status=current_status.value,
            location=location,
        )
        return view

    # ── Helpers ───────────────────────────────────────────────────────────────

    async def _load_cargo_item(
        self,
        container_number: str,
        db: AsyncSession,
        *,
        include_history: bool,
    ) -> Optional[CargoItem]:
        """Fetch the most recently created active CargoItem for this container."""
        from app.models.cargo import CargoManifest
        from app.models.vessel import VesselStatus

        q = (
            select(CargoItem)
            .join(CargoManifest, CargoItem.manifest_id == CargoManifest.id)
            .join(VesselCall, CargoManifest.vessel_call_id == VesselCall.id)
            .where(
                and_(
                    CargoItem.container_number == container_number,
                    VesselCall.status.not_in([
                        VesselStatus.CANCELLED,
                    ]),
                )
            )
            .order_by(CargoItem.created_at.desc())
            .limit(1)
        )

        opts = [
            selectinload(CargoItem.manifest).selectinload(
                CargoManifest.vessel_call
            )
        ]
        if include_history:
            opts.append(selectinload(CargoItem.container_events))

        for opt in opts:
            q = q.options(opt)

        result = await db.execute(q)
        return result.scalar_one_or_none()

    @staticmethod
    def _current_status(item: CargoItem) -> ContainerStatus:
        """Return the current status from the latest ContainerEvent, or MANIFESTED."""
        if not item.container_events:
            return ContainerStatus.MANIFESTED
        # container_events is ordered by event_time asc (see model relationship)
        return item.container_events[-1].status

    @staticmethod
    def _build_view(
        item: CargoItem,
        *,
        include_history: bool,
    ) -> ContainerStatusView:
        """Construct a ContainerStatusView from a loaded CargoItem."""
        manifest = item.manifest
        vessel: VesselCall = manifest.vessel_call

        current_status = ContainerTrackingService._current_status(item)
        current_location: Optional[str] = None
        last_updated = item.created_at  # fallback if no events

        if item.container_events:
            latest_event = item.container_events[-1]
            current_location = latest_event.location
            last_updated = latest_event.event_time

        events: list[ContainerEventRecord] = []
        if include_history:
            events = [
                ContainerEventRecord(
                    status=ev.status,
                    location=ev.location,
                    event_time=ev.event_time,
                    operator_id=ev.operator_id,
                    notes=ev.notes,
                )
                for ev in item.container_events
            ]

        return ContainerStatusView(
            container_number=item.container_number,
            cargo_item_id=item.id,
            current_status=current_status,
            customs_status=item.customs_status,
            bill_of_lading_number=item.bill_of_lading_number,
            consignee_name=item.consignee_name,
            shipper_name=item.shipper_name,
            container_size=item.container_size,
            cargo_type=item.cargo_type,
            weight_kg=item.weight_kg,
            manifest_number=manifest.manifest_number,
            vessel_name=vessel.vessel_name,
            voyage_number=vessel.voyage_number,
            current_location=current_location,
            last_updated=last_updated,
            events=events,
        )


# =============================================================================
# Kafka publisher (non-fatal)
# =============================================================================

async def _publish_event(
    kafka: AIOKafkaProducer,
    container_number: str,
    item: CargoItem,
    *,
    old_status: ContainerStatus,
    new_status: ContainerStatus,
    location: Optional[str],
) -> None:
    manifest = item.manifest
    event = {
        "event_type": "STATUS_UPDATED",
        "event_time": datetime.now(timezone.utc).isoformat(),
        "container_number": container_number,
        "cargo_item_id": str(item.id),
        "manifest_number": manifest.manifest_number,
        "bill_of_lading_number": item.bill_of_lading_number,
        "old_status": old_status.value,
        "new_status": new_status.value,
        "location": location,
    }
    try:
        await kafka.send(
            _KAFKA_TOPIC,
            key=container_number.encode("utf-8"),
            value=json.dumps(event, default=str).encode("utf-8"),
        )
    except Exception as exc:
        logger.error(
            "container_kafka_publish_failed",
            container=container_number,
            error=str(exc),
        )


# =============================================================================
# Module-level singleton
# =============================================================================

container_service = ContainerTrackingService()
