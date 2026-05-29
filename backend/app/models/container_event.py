"""ContainerEvent — physical status history for a container within the port.

Separates *physical* port status (this table) from *customs* clearance status
(cargo_items.customs_status set by ZATCA).  The two progress together but on
different clocks: a container can be physically YARD_IN while customs is still
PENDING, and a CUSTOMS_CLEARED container waits for an operator to confirm
AVAILABLE_FOR_PICKUP once duty is paid and release paperwork is complete.

Lifecycle
---------
MANIFESTED → DISCHARGED → YARD_IN → CUSTOMS_CLEARED
    → AVAILABLE_FOR_PICKUP → GATE_OUT → DELIVERED

One ContainerEvent row is written for each transition.  The current status
is always the most recent event's ``status`` column (ordered by ``event_time``).
The implicit initial state — before any event — is MANIFESTED, set when the
cargo manifest is accepted by PCS.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import Enum
from typing import TYPE_CHECKING, Optional

from sqlalchemy import DateTime, ForeignKey, Index, String, Text
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import PCSBase

if TYPE_CHECKING:
    from app.models.cargo import CargoItem
    from app.models.user import User


class ContainerStatus(str, Enum):
    """Physical port status of a single container.

    Mirrors the gate / terminal / customs workflow at a Saudi container terminal.
    """
    MANIFESTED          = "MANIFESTED"           # Declared in manifest pre-arrival
    DISCHARGED          = "DISCHARGED"           # Unloaded from vessel
    YARD_IN             = "YARD_IN"              # Moved to container yard block
    CUSTOMS_CLEARED     = "CUSTOMS_CLEARED"      # ZATCA clearance received
    AVAILABLE_FOR_PICKUP = "AVAILABLE_FOR_PICKUP" # Release order issued; duty paid
    GATE_OUT            = "GATE_OUT"             # Truck exited through port gate
    DELIVERED           = "DELIVERED"            # Confirmed delivery to consignee


class ContainerEvent(PCSBase):
    """Single status-transition event in a container's port lifecycle.

    One row is inserted each time a container's physical status changes.
    The *current* status is always the latest row for a given
    ``cargo_item_id`` (ordered by ``event_time DESC``).

    ``operator_id`` is nullable so the initial MANIFESTED event (written
    automatically by the manifest-acceptance flow) does not require a human
    operator.  All subsequent transitions require an authenticated OPERATOR
    or ADMIN.

    ``location`` is a free-text port location string used by terminal staff,
    e.g. "Berth 7 Hatch 3", "Block A Row 12 Bay 4 Tier 3", "Gate 2 — Exit".
    """

    __tablename__ = "container_events"

    container_number: Mapped[str] = mapped_column(
        String(11), nullable=False,
        comment="ISO 6346 container number — denormalised here for fast gate queries"
    )
    cargo_item_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("cargo_items.id", ondelete="CASCADE"),
        nullable=False,
    )
    status: Mapped[ContainerStatus] = mapped_column(
        SAEnum(ContainerStatus, native_enum=True, name="container_status_enum"),
        nullable=False,
    )
    # Free-text port location (yard coordinates, berth, gate lane, etc.)
    location: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    # Nullable: system-generated MANIFESTED events have no human operator
    operator_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # When the physical event happened (may precede database write by minutes)
    event_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False,
        comment="UTC timestamp when the physical port event occurred"
    )

    # ── Relationships ────────────────────────────────────────────────────────
    cargo_item: Mapped["CargoItem"] = relationship(
        "CargoItem",
        back_populates="container_events",
    )
    operator: Mapped[Optional["User"]] = relationship(
        "User",
        foreign_keys=[operator_id],
    )

    __table_args__ = (
        # Primary lookup: all events for a specific container number
        Index("ix_container_events_container_number", "container_number"),
        # Service-layer lookup: events for a cargo_item (with time ordering)
        Index("ix_container_events_cargo_item_id",    "cargo_item_id"),
        # Terminal dashboard: events by status (e.g. all AVAILABLE_FOR_PICKUP)
        Index("ix_container_events_status",           "status"),
        # Composite: latest event per cargo item — used by get_container_status
        Index(
            "ix_container_events_cargo_item_time",
            "cargo_item_id", "event_time",
        ),
        {
            "comment": (
                "Physical port-status history for individual containers. "
                "One row per status transition. Current status = latest row. "
                "Kafka topic: container.releases."
            )
        },
    )

    def __repr__(self) -> str:
        return (
            f"<ContainerEvent id={str(self.id)[:8]} "
            f"container={self.container_number!r} "
            f"status={self.status.value} "
            f"time={self.event_time.isoformat()}>"
        )
