"""CargoManifest and CargoItem — the cargo declaration hierarchy."""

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
    from app.models.container_event import ContainerEvent
    from app.models.stakeholder import Stakeholder
    from app.models.vessel import VesselCall


# =============================================================================
# Enumerations
# =============================================================================

class SubmissionMethod(str, Enum):
    PORTAL = "PORTAL"           # Submitted via the PCS web portal
    API = "API"                 # Submitted programmatically via REST API
    EDI = "EDI"                 # Electronic Data Interchange (EDIFACT/XML)
    EMAIL_LEGACY = "EMAIL_LEGACY"  # Legacy fallback; manual data entry required


class SubmissionStatus(str, Enum):
    DRAFT = "DRAFT"             # Saved but not yet formally submitted
    SUBMITTED = "SUBMITTED"     # Received by PCS; awaiting acceptance
    ACCEPTED = "ACCEPTED"       # Validated and accepted; forwarded to ZATCA
    REJECTED = "REJECTED"       # Failed validation; agent must correct and resubmit


class ManifestCustomsStatus(str, Enum):
    """Aggregate customs status for the entire cargo manifest."""
    PENDING = "PENDING"         # Submitted to ZATCA; awaiting response
    CLEARED = "CLEARED"         # All items cleared; cargo may be released
    HELD = "HELD"               # ZATCA has placed a hold on one or more items
    INSPECTION = "INSPECTION"   # Physical inspection ordered by customs


class ContainerSize(str, Enum):
    """ISO 668 standard container types used at Saudi container terminals."""
    GP_20 = "20GP"   # 20-foot general purpose — the standard TEU unit
    GP_40 = "40GP"   # 40-foot general purpose — 2 TEU
    HC_40 = "40HC"   # 40-foot high-cube (9'6" height) — most common import size
    HC_45 = "45HC"   # 45-foot high-cube — primarily intra-GCC road/rail
    OT_20 = "20OT"   # 20-foot open-top — oversized/heavy lift cargo
    OT_40 = "40OT"   # 40-foot open-top
    FR_20 = "20FR"   # 20-foot flat-rack — out-of-gauge (OOG) cargo
    FR_40 = "40FR"   # 40-foot flat-rack


class CargoType(str, Enum):
    GENERAL = "GENERAL"           # Standard packaged / palletised goods
    DANGEROUS = "DANGEROUS"       # IMDG class 1–9; requires IMDG cert
    REEFER = "REEFER"             # Temperature-controlled cargo (food, pharma)
    OUT_OF_GAUGE = "OUT_OF_GAUGE" # Exceeds standard ISO container envelope
    LIQUID_BULK = "LIQUID_BULK"   # Liquid cargo in isotanks or bulk tankers


class ItemCustomsStatus(str, Enum):
    """Per-container customs clearance status from ZATCA."""
    PENDING = "PENDING"     # Declaration submitted; ZATCA review in progress
    CLEARED = "CLEARED"     # ZATCA cleared; container may be released to consignee
    HELD = "HELD"           # ZATCA placed a hold; contact customs broker
    DUTY_PAID = "DUTY_PAID" # Duty assessed and paid; release order may be issued


# =============================================================================
# Models
# =============================================================================

class CargoManifest(PCSBase):
    """Master cargo declaration submitted before vessel arrival.

    Saudi Customs law requires shipping lines to submit a cargo manifest
    24–48 hours before vessel arrival (see infrastructure/kafka/topics_config.json,
    topic ``cargo.manifests``).  Each manifest covers all cargo on a single
    vessel call and is formally accepted or rejected by PCS before being
    forwarded to the ZATCA customs API.

    A manifest transitions through submission statuses (DRAFT → SUBMITTED →
    ACCEPTED/REJECTED) independently of the customs status (PENDING → CLEARED
    / HELD / INSPECTION).  The former tracks PCS processing; the latter tracks
    the ZATCA review outcome.

    One vessel call may have multiple manifests if the shipping line amends its
    declaration, but only one manifest should be in ACCEPTED state at a time.
    """

    __tablename__ = "cargo_manifests"

    vessel_call_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("vessel_calls.id", ondelete="CASCADE"),
        nullable=False,
    )
    # Assigned by PCS on creation; used as the reference in ZATCA submissions
    manifest_number: Mapped[str] = mapped_column(
        String(50), unique=True, nullable=False
    )
    total_containers: Mapped[int] = mapped_column(Integer, nullable=False)
    # Total gross cargo weight in metric tonnes; used for port dues calculation
    total_weight_mt: Mapped[Decimal] = mapped_column(
        Numeric(precision=12, scale=3), nullable=False,
        comment="Total cargo weight in metric tonnes"
    )
    submission_method: Mapped[SubmissionMethod] = mapped_column(
        SAEnum(SubmissionMethod, native_enum=True, name="submission_method_enum"),
        nullable=False,
    )
    submission_status: Mapped[SubmissionStatus] = mapped_column(
        SAEnum(SubmissionStatus, native_enum=True, name="submission_status_enum"),
        nullable=False,
        default=SubmissionStatus.DRAFT,
        server_default="DRAFT",
    )
    customs_status: Mapped[ManifestCustomsStatus] = mapped_column(
        SAEnum(ManifestCustomsStatus, native_enum=True, name="manifest_customs_status_enum"),
        nullable=False,
        default=ManifestCustomsStatus.PENDING,
        server_default="PENDING",
    )
    # The freight forwarder or shipping agent who submitted the manifest
    submitted_by: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("stakeholders.id", ondelete="RESTRICT"),
        nullable=False,
    )
    submitted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )

    # ── Relationships ────────────────────────────────────────────────────────
    vessel_call: Mapped["VesselCall"] = relationship(
        "VesselCall",
        back_populates="cargo_manifests",
    )
    submitted_by_stakeholder: Mapped["Stakeholder"] = relationship(
        "Stakeholder",
        foreign_keys=[submitted_by],
        back_populates="cargo_manifests",
    )
    items: Mapped[list["CargoItem"]] = relationship(
        "CargoItem",
        back_populates="manifest",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        Index("ix_cargo_manifests_manifest_number",  "manifest_number"),
        Index("ix_cargo_manifests_vessel_call_id",   "vessel_call_id"),
        Index("ix_cargo_manifests_submitted_by",     "submitted_by"),
        Index("ix_cargo_manifests_customs_status",   "customs_status"),
        # Berth planner / operations view: manifests pending customs for a vessel
        Index(
            "ix_cargo_manifests_vessel_customs",
            "vessel_call_id", "customs_status",
        ),
        {
            "comment": (
                "Master cargo declarations submitted by shipping lines before vessel "
                "arrival. Forwarded to ZATCA after PCS acceptance. "
                "Kafka topic: cargo.manifests."
            )
        },
    )

    def __repr__(self) -> str:
        return (
            f"<CargoManifest id={str(self.id)[:8]} "
            f"number={self.manifest_number!r} "
            f"submission={self.submission_status.value} "
            f"customs={self.customs_status.value}>"
        )


class CargoItem(PCSBase):
    """Individual container or cargo unit within a CargoManifest.

    Each CargoItem represents one container (for container vessels) or one
    cargo lot (for bulk/general cargo).  Container numbers follow ISO 6346:
    4 alpha owner code + 6 numeric serial + 1 check digit = 11 characters.

    Dangerous goods fields (``imdg_class``, ``un_number``) are required when
    ``cargo_type == DANGEROUS``.  Reefer fields (``reefer_temp_celsius``) are
    required when ``cargo_type == REEFER``.  Application-layer validation
    (Pydantic) enforces these conditional requirements; the DB permits NULL to
    accommodate non-dangerous / non-reefer items.

    The ``bill_of_lading_number`` is the primary key used by freight forwarders
    and consignees to identify their cargo.  It is also the Kafka message key
    for events on the ``cargo.manifests`` topic.
    """

    __tablename__ = "cargo_items"

    manifest_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("cargo_manifests.id", ondelete="CASCADE"),
        nullable=False,
    )
    # ISO 6346: 3 owner + 1 category (always U) + 6 serial + 1 check digit
    container_number: Mapped[str] = mapped_column(String(11), nullable=False)
    container_size: Mapped[ContainerSize] = mapped_column(
        SAEnum(ContainerSize, native_enum=True, name="container_size_enum"),
        nullable=False,
    )
    cargo_type: Mapped[CargoType] = mapped_column(
        SAEnum(CargoType, native_enum=True, name="cargo_type_enum"),
        nullable=False,
    )
    # Plain-language description of goods (e.g., "Frozen chicken, halal certified")
    commodity_description: Mapped[str] = mapped_column(String(500), nullable=False)
    # HS code: 6-digit WCO base code; Saudi ZATCA uses 10-digit national code
    hs_code: Mapped[str] = mapped_column(
        String(10), nullable=False,
        comment="Harmonized System commodity code; 6–10 digits"
    )
    # Gross weight in kilograms; 12 digits covers up to 999,999,999.999 kg
    weight_kg: Mapped[Decimal] = mapped_column(
        Numeric(precision=12, scale=3), nullable=False,
        comment="Gross weight of cargo including packaging, in kilograms"
    )
    # CBM: cubic metres; 8 digits covers containers up to 99,999.999 m³
    volume_cbm: Mapped[Decimal] = mapped_column(
        Numeric(precision=8, scale=3), nullable=False,
        comment="Volume in cubic metres"
    )
    shipper_name: Mapped[str] = mapped_column(String(200), nullable=False)
    consignee_name: Mapped[str] = mapped_column(String(200), nullable=False)
    # Carrier-issued B/L reference; Kafka message key for cargo.manifests topic
    bill_of_lading_number: Mapped[str] = mapped_column(String(50), nullable=False)
    seal_number: Mapped[str] = mapped_column(String(20), nullable=False)

    # ── Dangerous goods (required when cargo_type == DANGEROUS) ─────────────
    # IMDG class: e.g., "3" (flammable liquid), "6.1" (toxic), "8" (corrosive)
    imdg_class: Mapped[Optional[str]] = mapped_column(
        String(10), nullable=True,
        comment="IMDG hazard class; mandatory for DANGEROUS cargo_type"
    )
    # UN Number: 4-digit code identifying the hazardous substance (e.g., "1203" for petrol)
    un_number: Mapped[Optional[str]] = mapped_column(
        String(6), nullable=True,
        comment="UN hazardous goods number (4 digits); mandatory for DANGEROUS cargo_type"
    )

    # ── Reefer cargo (required when cargo_type == REEFER) ───────────────────
    # Range: typically -30°C (frozen fish) to +15°C (fruit/vegetables)
    reefer_temp_celsius: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(precision=5, scale=2), nullable=True,
        comment="Required set-point temperature in °C; mandatory for REEFER cargo_type"
    )

    customs_status: Mapped[ItemCustomsStatus] = mapped_column(
        SAEnum(ItemCustomsStatus, native_enum=True, name="item_customs_status_enum"),
        nullable=False,
        default=ItemCustomsStatus.PENDING,
        server_default="PENDING",
    )

    # ── Relationships ────────────────────────────────────────────────────────
    manifest: Mapped["CargoManifest"] = relationship(
        "CargoManifest",
        back_populates="items",
    )
    container_events: Mapped[list["ContainerEvent"]] = relationship(
        "ContainerEvent",
        back_populates="cargo_item",
        cascade="all, delete-orphan",
        order_by="ContainerEvent.event_time",
    )

    __table_args__ = (
        # Container number is the primary field freight forwarders search by
        Index("ix_cargo_items_container_number",    "container_number"),
        Index("ix_cargo_items_manifest_id",         "manifest_id"),
        Index("ix_cargo_items_bill_of_lading",      "bill_of_lading_number"),
        Index("ix_cargo_items_customs_status",      "customs_status"),
        Index("ix_cargo_items_cargo_type",          "cargo_type"),
        # Release workflow: items in a manifest that are not yet cleared
        Index(
            "ix_cargo_items_manifest_customs",
            "manifest_id", "customs_status",
        ),
        # ISO 6346 container number: 4 uppercase alpha + 7 digits (11 chars total)
        CheckConstraint(
            "container_number ~ '^[A-Z]{4}[0-9]{7}$'",
            name="ck_cargo_items_container_number_iso6346",
        ),
        # HS code: 6–10 digits only, no letters
        CheckConstraint(
            "hs_code ~ '^[0-9]{6,10}$'",
            name="ck_cargo_items_hs_code_format",
        ),
        CheckConstraint(
            "weight_kg > 0",
            name="ck_cargo_items_weight_positive",
        ),
        CheckConstraint(
            "volume_cbm > 0",
            name="ck_cargo_items_volume_positive",
        ),
        {
            "comment": (
                "Individual containers or cargo lots within a manifest. "
                "Container numbers must conform to ISO 6346. "
                "Kafka message key: bill_of_lading_number."
            )
        },
    )

    def __repr__(self) -> str:
        return (
            f"<CargoItem id={str(self.id)[:8]} "
            f"container={self.container_number!r} "
            f"type={self.cargo_type.value} "
            f"customs={self.customs_status.value}>"
        )
