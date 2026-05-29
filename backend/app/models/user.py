"""User — portal account for a person working for a Stakeholder organisation."""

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
    from app.models.stakeholder import Stakeholder


class UserRole(str, Enum):
    ADMIN = "ADMIN"               # Port Authority system administrators
    AGENT = "AGENT"               # Shipping agents and freight forwarder staff
    OPERATOR = "OPERATOR"         # Port operations staff (berth planners, etc.)
    VIEWER = "VIEWER"             # Read-only observers (e.g., bank officers)
    CUSTOMS_OFFICER = "CUSTOMS_OFFICER"  # ZATCA-accredited customs staff


class User(PCSBase):
    """Portal login account for an individual working for a Stakeholder.

    One stakeholder (e.g., a shipping line) will have many users (operations
    clerks, managers, IT staff). Each user authenticates with a username and
    bcrypt-hashed password, receives a JWT on login, and operates within the
    permissions granted by their ``role``.

    Role access summary
    -------------------
    ADMIN            full system access; approves stakeholders; manages users
    AGENT            submits manifests, updates vessel calls for their stakeholder
    OPERATOR         read/write on vessel and berth operations; no auth management
    VIEWER           read-only across all resources visible to their stakeholder
    CUSTOMS_OFFICER  read access to customs declarations; write ZATCA status updates

    ``hashed_password`` stores a bcrypt digest (passlib).  The plaintext password
    never persists; it is validated at login time and discarded immediately.
    """

    __tablename__ = "users"

    # ON DELETE RESTRICT: prevents removing a stakeholder while users remain.
    # The stakeholder must be deactivated (is_active=False) before deletion.
    stakeholder_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("stakeholders.id", ondelete="RESTRICT"),
        nullable=False,
    )
    username: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[UserRole] = mapped_column(
        SAEnum(UserRole, native_enum=True, name="user_role_enum"),
        nullable=False,
        default=UserRole.AGENT,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    last_login: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # ── Relationships ────────────────────────────────────────────────────────
    # Two paths exist between users and stakeholders (stakeholder_id and
    # approved_by), so every relationship carries explicit foreign_keys.

    stakeholder: Mapped["Stakeholder"] = relationship(
        "Stakeholder",
        foreign_keys=[stakeholder_id],          # FK lives on THIS table
        back_populates="users",
    )
    approved_stakeholders: Mapped[list["Stakeholder"]] = relationship(
        "Stakeholder",
        foreign_keys="[Stakeholder.approved_by]", # FK lives on Stakeholder
        back_populates="approving_user",
    )

    __table_args__ = (
        Index("ix_users_username",       "username"),
        Index("ix_users_email",          "email"),
        Index("ix_users_stakeholder_id", "stakeholder_id"),
        Index("ix_users_role",           "role"),
        Index("ix_users_is_active",      "is_active"),
        {
            "comment": (
                "Portal accounts for individuals operating within a stakeholder "
                "organisation. Authenticated via JWT; authorised by role."
            )
        },
    )

    def __repr__(self) -> str:
        return (
            f"<User id={str(self.id)[:8]} "
            f"username={self.username!r} "
            f"role={self.role.value} "
            f"active={self.is_active}>"
        )
