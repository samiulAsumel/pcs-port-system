"""VesselCall — a single port call (arrival + departure) by a named vessel."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import TYPE_CHECKING, Optional

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
)
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import PCSBase

if TYPE_CHECKING:
    from app.models.cargo import CargoManifest
    from app.models.stakeholder import Stakeholder


class VesselType(str, Enum):
    CONTAINER = "CONTAINER"        # Full-container load (FCL/LCL) vessels
    BULK = "BULK"                  # Dry bulk: grain, coal, ore
    TANKER = "TANKER"              # Liquid bulk: crude oil, chemicals, LPG
    RORO = "RORO"                  # Roll-on/Roll-off: vehicles, heavy equipment
    GENERAL_CARGO = "GENERAL_CARGO"  # Breakbulk / mixed general cargo
    PASSENGER = "PASSENGER"        # Cruise ships and passenger ferries


class VesselStatus(str, Enum):
    EXPECTED = "EXPECTED"          # ETA notified; vessel has not yet arrived
    AT_ANCHORAGE = "AT_ANCHORAGE"  # Arrived in port waters; awaiting berth
    BERTHED = "BERTHED"            # Alongside quay; cargo operations active
    DEPARTED = "DEPARTED"          # ATD recorded; vessel call is closed
    CANCELLED = "CANCELLED"        # Arrival cancelled by agent or VTS


class VesselPurpose(str, Enum):
    IMPORT = "IMPORT"     # Unloading cargo for Saudi importers
    EXPORT = "EXPORT"     # Loading cargo for overseas consignees
    TRANSIT = "TRANSIT"   # Through-shipment; cargo does not clear Saudi customs
    BUNKERING = "BUNKERING"  # Taking on fuel only; no cargo exchange
    REPAIR = "REPAIR"     # Dry-dock or alongside repair; no cargo operations


class VesselCall(PCSBase):
    """A single port call: the full lifecycle of one vessel visit.

    One vessel (identified by IMO number) may call at the port many times.
    Each visit is a separate ``VesselCall`` row, linked to a shipping agent
    (the Stakeholder responsible for port dues and operational coordination).

    Physical dimensions (LOA, beam, draft) are used by berth planners to
    allocate an appropriate berth.  ``draft_arrival`` is the actual loaded
    draft at time of arrival — it may differ from ``draft_max`` (design
    maximum) and must not exceed the berth's permissible draft.

    Timeline fields
    ---------------
    eta / etd   Estimated times — updated by the agent as the voyage progresses.
    ata / atd   Actual times — set by Port Authority VTS on physical arrival/departure.
                Null until the event occurs.

    Voyage identification
    ----------------------
    IMO numbers are permanent vessel identifiers (7 digits).  A voyage_number
    is issued per sailing by the shipping line (e.g., "0WB1JW8MA").
    The combination (imo_number, voyage_number) should be unique per year,
    but no DB constraint is applied because carriers occasionally reuse voyage
    numbers.  Use the UUID primary key for unambiguous referencing.
    """

    __tablename__ = "vessel_calls"

    # ── Vessel identity ──────────────────────────────────────────────────────
    # IMO numbers are exactly 7 digits. The check constraint enforces this at
    # the database level in addition to Pydantic validation in the API layer.
    imo_number: Mapped[str] = mapped_column(
        String(7), nullable=False
    )
    vessel_name: Mapped[str] = mapped_column(String(100), nullable=False)
    vessel_type: Mapped[VesselType] = mapped_column(
        SAEnum(VesselType, native_enum=True, name="vessel_type_enum"),
        nullable=False,
    )
    # ISO 3166-1 alpha-2 flag state (e.g., "SA", "PA", "LR", "BS")
    flag_state: Mapped[str] = mapped_column(String(2), nullable=False)

    # ── Physical dimensions ──────────────────────────────────────────────────
    # LOA (Length Overall): largest Saudi port berths handle ~400 m; 7 digits
    # covers 0.01–99999.99 m with 2 decimal places.
    loa: Mapped[Decimal] = mapped_column(
        Numeric(precision=7, scale=2), nullable=False,
        comment="Length Overall in metres"
    )
    # Beam: widest container vessels ~60 m; 5 digits covers 0.01–999.99 m.
    beam: Mapped[Decimal] = mapped_column(
        Numeric(precision=5, scale=2), nullable=False,
        comment="Breadth moulded in metres"
    )
    # Structural maximum draft (design limit). 5 digits covers 0.01–99.99 m.
    draft_max: Mapped[Decimal] = mapped_column(
        Numeric(precision=5, scale=2), nullable=False,
        comment="Structural maximum draft in metres"
    )
    # Actual laden draft at arrival — must not exceed berth permissible draft.
    draft_arrival: Mapped[Decimal] = mapped_column(
        Numeric(precision=5, scale=2), nullable=False,
        comment="Actual arrival draft in metres; used for berth clearance check"
    )
    gross_tonnage: Mapped[int] = mapped_column(Integer, nullable=False)
    net_tonnage: Mapped[int] = mapped_column(Integer, nullable=False)

    # ── Agency ───────────────────────────────────────────────────────────────
    # The shipping agent (Stakeholder) responsible for this vessel call:
    # port dues, pilotage booking, crew welfare, and cargo coordination.
    shipping_agent_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("stakeholders.id", ondelete="RESTRICT"),
        nullable=False,
    )

    # ── Timeline ─────────────────────────────────────────────────────────────
    # All stored with timezone (UTC internally; display in Arabia Standard Time
    # UTC+3 is the API consumer's responsibility).
    eta: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False,
        comment="Estimated Time of Arrival (UTC); updated by agent until ATA is set"
    )
    ata: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True,
        comment="Actual Time of Arrival (UTC); set by VTS on pilot boarding"
    )
    etd: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False,
        comment="Estimated Time of Departure (UTC)"
    )
    atd: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True,
        comment="Actual Time of Departure (UTC); set by VTS; closes the vessel call"
    )

    # ── Operational ──────────────────────────────────────────────────────────
    berth_assigned: Mapped[Optional[str]] = mapped_column(
        String(20), nullable=True,
        comment="Berth code assigned by berth planner (e.g., 'N-12', 'SQ-4')"
    )
    status: Mapped[VesselStatus] = mapped_column(
        SAEnum(VesselStatus, native_enum=True, name="vessel_status_enum"),
        nullable=False,
        default=VesselStatus.EXPECTED,
        server_default="EXPECTED",
    )
    voyage_number: Mapped[str] = mapped_column(String(20), nullable=False)
    # UN LOCODE preferred (e.g., "AEDXB" for Dubai, "CNSHA" for Shanghai)
    last_port: Mapped[str] = mapped_column(String(100), nullable=False)
    next_port: Mapped[str] = mapped_column(String(100), nullable=False)
    purpose: Mapped[VesselPurpose] = mapped_column(
        SAEnum(VesselPurpose, native_enum=True, name="vessel_purpose_enum"),
        nullable=False,
    )

    # ── Relationships ────────────────────────────────────────────────────────
    shipping_agent: Mapped["Stakeholder"] = relationship(
        "Stakeholder",
        back_populates="vessel_calls",
    )
    cargo_manifests: Mapped[list["CargoManifest"]] = relationship(
        "CargoManifest",
        back_populates="vessel_call",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        # Queried constantly: "find all active vessel calls", AIS feed updates
        Index("ix_vessel_calls_imo_number",  "imo_number"),
        Index("ix_vessel_calls_status",      "status"),
        # Berth planner dashboard: upcoming arrivals sorted by ETA
        Index("ix_vessel_calls_eta",         "eta"),
        Index("ix_vessel_calls_agent",       "shipping_agent_id"),
        # Composite: most common dashboard query — active calls for an agent
        Index(
            "ix_vessel_calls_agent_status",
            "shipping_agent_id", "status",
        ),
        CheckConstraint(
            "imo_number ~ '^[0-9]{7}$'",
            name="ck_vessel_calls_imo_format",
        ),
        CheckConstraint(
            "length(flag_state) = 2",
            name="ck_vessel_calls_flag_state_length",
        ),
        CheckConstraint(
            "draft_arrival <= draft_max",
            name="ck_vessel_calls_arrival_draft_within_max",
        ),
        {
            "comment": (
                "One row per vessel port call. Covers the full lifecycle from "
                "EXPECTED through BERTHED to DEPARTED. Linked to cargo manifests, "
                "berth schedules, and Kafka vessel.arrivals events."
            )
        },
    )

    def __repr__(self) -> str:
        return (
            f"<VesselCall id={str(self.id)[:8]} "
            f"imo={self.imo_number} "
            f"name={self.vessel_name!r} "
            f"voyage={self.voyage_number!r} "
            f"status={self.status.value}>"
        )
