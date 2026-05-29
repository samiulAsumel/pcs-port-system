"""Stakeholder — registered organisation authorised to operate in the port."""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import Enum
from typing import TYPE_CHECKING, Optional

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, String
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import PCSBase

if TYPE_CHECKING:
    from app.models.cargo import CargoManifest
    from app.models.user import User
    from app.models.vessel import VesselCall


class StakeholderType(str, Enum):
    SHIPPING_LINE = "SHIPPING_LINE"
    FREIGHT_FORWARDER = "FREIGHT_FORWARDER"
    CUSTOMS_BROKER = "CUSTOMS_BROKER"
    TRUCKING_COMPANY = "TRUCKING_COMPANY"
    SURVEYOR = "SURVEYOR"
    PORT_AUTHORITY = "PORT_AUTHORITY"
    BANK = "BANK"


class Stakeholder(PCSBase):
    """Organisation registered in the Port Community System.

    All port operations require a stakeholder account:
    - SHIPPING_LINE       submits vessel arrival notifications and cargo manifests
    - FREIGHT_FORWARDER   files customs declarations and manages consignee releases
    - CUSTOMS_BROKER      interfaces with ZATCA on behalf of importers/exporters
    - TRUCKING_COMPANY    books container deliveries and manages gate-in/out
    - SURVEYOR            issues certificates of condition and weight
    - PORT_AUTHORITY      administers the system and approves other stakeholders
    - BANK                issues letters of credit for cargo release

    New registrations start as inactive and require Port Authority approval
    (``approved_at`` / ``approved_by``) before gaining operational access.

    Circular FK note
    ----------------
    ``approved_by`` references ``users.id``, and ``User.stakeholder_id``
    references ``stakeholders.id``.  SQLAlchemy resolves this via
    ``use_alter=True``, which emits the FK as a post-CREATE ALTER TABLE
    statement so neither table needs the other to exist first.
    """

    __tablename__ = "stakeholders"

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    stakeholder_type: Mapped[StakeholderType] = mapped_column(
        SAEnum(StakeholderType, native_enum=True, name="stakeholder_type_enum"),
        nullable=False,
    )
    # Saudi Ministry of Transport / MAWANI-issued operating licence
    license_number: Mapped[str] = mapped_column(
        String(50), unique=True, nullable=False
    )
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    phone: Mapped[str] = mapped_column(String(30), nullable=False)
    address: Mapped[str] = mapped_column(String(500), nullable=False)
    # ISO 3166-1 alpha-2 — "SA" for Saudi entities, others for foreign agents
    country: Mapped[str] = mapped_column(String(2), nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    approved_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # Deferred FK (use_alter=True) breaks the circular dependency with users.
    # ON DELETE SET NULL: if the approving user is removed, preserve the record.
    approved_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey(
            "users.id",
            use_alter=True,
            name="fk_stakeholders_approved_by_user",
            ondelete="SET NULL",
        ),
        nullable=True,
    )

    # ── Relationships ────────────────────────────────────────────────────────
    # Two paths exist between stakeholders and users (approved_by and
    # stakeholder_id), so every relationship must carry explicit foreign_keys.

    approving_user: Mapped[Optional["User"]] = relationship(
        "User",
        foreign_keys=[approved_by],          # FK lives on THIS table
        back_populates="approved_stakeholders",
    )
    users: Mapped[list["User"]] = relationship(
        "User",
        foreign_keys="[User.stakeholder_id]", # FK lives on User
        back_populates="stakeholder",
    )
    vessel_calls: Mapped[list["VesselCall"]] = relationship(
        "VesselCall",
        back_populates="shipping_agent",
    )
    cargo_manifests: Mapped[list["CargoManifest"]] = relationship(
        "CargoManifest",
        foreign_keys="[CargoManifest.submitted_by]",
        back_populates="submitted_by_stakeholder",
    )

    __table_args__ = (
        Index("ix_stakeholders_license_number", "license_number"),
        Index("ix_stakeholders_type",           "stakeholder_type"),
        Index("ix_stakeholders_is_active",      "is_active"),
        {
            "comment": (
                "Organisations registered to operate in the port community. "
                "All API access is scoped to a stakeholder."
            )
        },
    )

    def __repr__(self) -> str:
        return (
            f"<Stakeholder id={str(self.id)[:8]} "
            f"name={self.name!r} "
            f"type={self.stakeholder_type.value} "
            f"active={self.is_active}>"
        )
