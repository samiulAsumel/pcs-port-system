"""Notification templates and delivery audit log.

Two tables:
  notification_templates  — parameterised message bodies keyed by
                            (event_type, channel, language).  Seeded
                            by migration 003; editable via Django-admin or
                            a future admin API.
  notification_log        — one row per send attempt (SENT / FAILED).
                            Retention: 90 days (partitioning is Week 9 work).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import Enum
from typing import TYPE_CHECKING, Optional

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import PCSBase


class NotificationChannel(str, Enum):
    EMAIL    = "EMAIL"
    SMS      = "SMS"
    WHATSAPP = "WHATSAPP"


class NotificationStatus(str, Enum):
    SENT    = "SENT"
    FAILED  = "FAILED"
    PENDING = "PENDING"


class NotificationTemplate(PCSBase):
    """Parameterised message template for one event type / channel / language.

    ``body`` uses Python brace-style placeholders, e.g. ``{vessel_name}``.
    Unknown keys are rendered as-is (safe rendering via _DefaultDict).
    ``subject`` is only used for EMAIL channel.

    Uniqueness: one active template per (event_type, channel, language) trio.
    Multiple templates can co-exist if ``is_active=False`` (archived history).
    """

    __tablename__ = "notification_templates"

    event_type: Mapped[str] = mapped_column(String(60), nullable=False)
    channel: Mapped[NotificationChannel] = mapped_column(
        SAEnum(NotificationChannel, native_enum=True, name="notification_channel_enum"),
        nullable=False,
    )
    # ISO 639-1: 'en' English, 'ar' Arabic
    language: Mapped[str] = mapped_column(String(2), nullable=False)
    # Only used when channel == EMAIL
    subject: Mapped[Optional[str]] = mapped_column(String(250), nullable=True)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )

    log_entries: Mapped[list["NotificationLog"]] = relationship(
        "NotificationLog", back_populates="template"
    )

    __table_args__ = (
        Index(
            "ix_notification_templates_lookup",
            "event_type", "channel", "language", "is_active",
        ),
        {
            "comment": (
                "Parameterised notification templates per event type, channel, and language. "
                "Seeded by migration 003_notifications."
            )
        },
    )

    def __repr__(self) -> str:
        return (
            f"<NotificationTemplate {self.event_type} "
            f"{self.channel.value} [{self.language}]>"
        )


class NotificationLog(PCSBase):
    """Audit record for every notification attempt.

    A row is written for each attempt (including retries).  The ``retry_count``
    field records how many previous attempts failed before this one.  When
    ``status == FAILED`` the ``error_message`` describes the last error.

    ``payload_json`` stores the full rendering context (variables dict) so
    CloudWatch Insights can reconstruct what was sent without decoding templates.
    """

    __tablename__ = "notification_log"

    # Destination address: email address, E.164 phone number, or WA number
    recipient: Mapped[str] = mapped_column(String(255), nullable=False)
    channel: Mapped[NotificationChannel] = mapped_column(
        SAEnum(NotificationChannel, native_enum=True, name="notification_channel_enum"),
        nullable=False,
    )
    event_type: Mapped[str] = mapped_column(String(60), nullable=False)
    # Nullable: FAILED rows may not have resolved a template
    template_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("notification_templates.id", ondelete="SET NULL"),
        nullable=True,
    )
    status: Mapped[NotificationStatus] = mapped_column(
        SAEnum(NotificationStatus, native_enum=True, name="notification_status_enum"),
        nullable=False,
    )
    # Populated on SENT; null on FAILED
    sent_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # 0 = first attempt, 1 = first retry, 2 = second retry
    retry_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    payload_json: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)

    template: Mapped[Optional["NotificationTemplate"]] = relationship(
        "NotificationTemplate",
        back_populates="log_entries",
        foreign_keys=[template_id],
    )

    __table_args__ = (
        Index("ix_notification_log_recipient",  "recipient"),
        Index("ix_notification_log_event_type", "event_type"),
        Index("ix_notification_log_status",     "status"),
        Index("ix_notification_log_sent_at",    "sent_at"),
        {
            "comment": (
                "Audit log of all notification attempts. "
                "One row per send attempt (retries each get their own row). "
                "Retention: 90 days."
            )
        },
    )

    def __repr__(self) -> str:
        return (
            f"<NotificationLog {self.event_type} → {self.recipient!r} "
            f"[{self.channel.value}] {self.status.value}>"
        )
