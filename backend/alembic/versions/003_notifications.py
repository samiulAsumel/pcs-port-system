"""Add notification_templates and notification_log tables

Revision ID: 003
Revises: 002
Create Date: 2026-05-29 00:00:00.000000+00:00

Creates:
  1. notification_templates  — parameterised message templates per event /
                               channel / language.  Seeded with defaults for
                               all event types used by notification_service.py.
  2. notification_log        — audit record for every send attempt.

New PostgreSQL enum types:
  notification_channel_enum  — EMAIL | SMS | WHATSAPP
  notification_status_enum   — SENT | FAILED | PENDING
"""

from __future__ import annotations

import uuid

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision     = "003"
down_revision = "002"
branch_labels = None
depends_on    = None


# =============================================================================
# upgrade
# =============================================================================

def upgrade() -> None:

    # ── notification_templates ─────────────────────────────────────────────────
    op.create_table(
        "notification_templates",
        sa.Column("id", postgresql.UUID(as_uuid=False), nullable=False),
        sa.Column("event_type", sa.String(60), nullable=False),
        sa.Column(
            "channel",
            sa.Enum("EMAIL", "SMS", "WHATSAPP",
                    name="notification_channel_enum",
                    native_enum=True, create_type=True),
            nullable=False,
        ),
        sa.Column("language",   sa.String(2),    nullable=False),
        sa.Column("subject",    sa.String(250),  nullable=True),
        sa.Column("body",       sa.Text(),        nullable=False),
        sa.Column("is_active",  sa.Boolean(),    nullable=False, server_default="true"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
        sa.PrimaryKeyConstraint("id", name="pk_notification_templates"),
        comment="Parameterised notification templates per event type, channel, and language.",
    )
    op.create_index(
        "ix_notification_templates_lookup",
        "notification_templates",
        ["event_type", "channel", "language", "is_active"],
    )

    # ── notification_log ──────────────────────────────────────────────────────
    op.create_table(
        "notification_log",
        sa.Column("id", postgresql.UUID(as_uuid=False), nullable=False),
        sa.Column("recipient",      sa.String(255), nullable=False),
        sa.Column(
            "channel",
            sa.Enum("EMAIL", "SMS", "WHATSAPP",
                    name="notification_channel_enum",
                    native_enum=True, create_type=False),  # enum already created above
            nullable=False,
        ),
        sa.Column("event_type",     sa.String(60),  nullable=False),
        sa.Column("template_id",    postgresql.UUID(as_uuid=False), nullable=True),
        sa.Column(
            "status",
            sa.Enum("SENT", "FAILED", "PENDING",
                    name="notification_status_enum",
                    native_enum=True, create_type=True),
            nullable=False,
        ),
        sa.Column("sent_at",        sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_message",  sa.Text(),  nullable=True),
        sa.Column("retry_count",    sa.Integer(), nullable=False, server_default="0"),
        sa.Column("payload_json",   postgresql.JSONB(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
        sa.PrimaryKeyConstraint("id", name="pk_notification_log"),
        sa.ForeignKeyConstraint(
            ["template_id"], ["notification_templates.id"],
            name="fk_notification_log_template",
            ondelete="SET NULL",
        ),
        comment="Audit log of all notification send attempts. One row per attempt.",
    )
    op.create_index("ix_notification_log_recipient",  "notification_log", ["recipient"])
    op.create_index("ix_notification_log_event_type", "notification_log", ["event_type"])
    op.create_index("ix_notification_log_status",     "notification_log", ["status"])
    op.create_index("ix_notification_log_sent_at",    "notification_log", ["sent_at"])

    # ── Seed default templates ─────────────────────────────────────────────────
    # These templates are the DB equivalent of _DEFAULT_TEMPLATES in
    # notification_service.py.  They are seeded here so operators can edit
    # them via a future admin UI without a code deploy.
    _seed_templates()


def _seed_templates() -> None:
    """Insert default notification templates used by notification_service.py."""

    rows = [
        # ── Vessel ETA updated ──────────────────────────────────────────────
        {
            "event_type": "VESSEL_ETA_UPDATED", "channel": "EMAIL", "language": "en",
            "subject": "ETA Update: {vessel_name} / Voyage {voyage_number}",
            "body": (
                "Dear {recipient_name},\n\n"
                "Vessel {vessel_name} (IMO {imo_number}, Voyage {voyage_number}) "
                "ETA has been updated via AIS:\n"
                "  Previous: {old_eta}\n"
                "  New:      {new_eta}\n\n"
                "Port Operations Centre\n{port_name}\nTel: {port_phone}"
            ),
        },
        {
            "event_type": "VESSEL_ETA_UPDATED", "channel": "EMAIL", "language": "ar",
            "subject": "تحديث وقت الوصال: {vessel_name} / الرحلة {voyage_number}",
            "body": (
                "عزيزي {recipient_name}،\n\n"
                "تم تحديث وقت الوصول المتوقع للسفينة {vessel_name} (الرحلة {voyage_number}):\n"
                "  السابق: {old_eta}\n  الجديد: {new_eta}\n\n"
                "مركز عمليات الميناء\n{port_name}\nهاتف: {port_phone}"
            ),
        },
        # ── Vessel call approved ────────────────────────────────────────────
        {
            "event_type": "VESSEL_CALL_APPROVED", "channel": "EMAIL", "language": "en",
            "subject": "Vessel Call Approved: {vessel_name} / Voyage {voyage_number}",
            "body": (
                "Dear {recipient_name},\n\n"
                "Vessel call for {vessel_name} (Voyage {voyage_number}) has been approved.\n"
                "  ETA:   {eta}\n  Berth: {berth_assigned}\n\n"
                "All manifests must be submitted 24 h before arrival.\n\n"
                "Port Operations Centre\n{port_name}"
            ),
        },
        {
            "event_type": "VESSEL_CALL_APPROVED", "channel": "EMAIL", "language": "ar",
            "subject": "تم قبول نداء السفينة: {vessel_name}",
            "body": (
                "عزيزي {recipient_name}،\n\n"
                "تم قبول نداء السفينة {vessel_name} (الرحلة {voyage_number}).\n"
                "  وقت الوصول: {eta}\n  الرصيف: {berth_assigned}\n\n"
                "يجب تقديم بيانات الشحن قبل 24 ساعة من الوصول.\n\n"
                "مركز عمليات الميناء\n{port_name}"
            ),
        },
        # ── Customs cleared ─────────────────────────────────────────────────
        {
            "event_type": "CUSTOMS_CLEARED", "channel": "EMAIL", "language": "en",
            "subject": "Customs Cleared: Container {container_number}",
            "body": (
                "Dear {recipient_name},\n\n"
                "Container {container_number} (B/L {bl_number}) has been cleared by ZATCA.\n"
                "  Reference: {zatca_reference}\n  Duties:    SAR {duties_sar}\n\n"
                "A delivery order will be issued separately.\n\n"
                "Port Operations Centre\n{port_name}\nTel: {port_phone}"
            ),
        },
        {
            "event_type": "CUSTOMS_CLEARED", "channel": "SMS", "language": "ar",
            "subject": None,
            "body": (
                "ميناء {port_name}: تم تخليص الحاوية {container_number} جمركياً. "
                "مرجع: {zatca_reference}."
            ),
        },
        # ── Customs held ────────────────────────────────────────────────────
        {
            "event_type": "CUSTOMS_HELD", "channel": "EMAIL", "language": "en",
            "subject": "Customs Hold — Action Required: Container {container_number}",
            "body": (
                "Dear {recipient_name},\n\n"
                "Container {container_number} has been placed on CUSTOMS HOLD by ZATCA.\n"
                "  Reference: {zatca_reference}\n  Reason:    {hold_reason}\n\n"
                "Contact our customs desk immediately: {port_phone}\n\n"
                "يرجى الاتصال بمكتب الجمارك فوراً.\n\n"
                "Port Operations Centre\n{port_name}"
            ),
        },
        {
            "event_type": "CUSTOMS_HELD", "channel": "SMS", "language": "ar",
            "subject": None,
            "body": (
                "ميناء {port_name}: الحاوية {container_number} موقوفة جمركياً. "
                "يرجى الاتصال بـ {port_phone} مرجع {zatca_reference}."
            ),
        },
        # ── Customs inspection ──────────────────────────────────────────────
        {
            "event_type": "CUSTOMS_INSPECTION", "channel": "EMAIL", "language": "en",
            "subject": "Physical Inspection Required: Container {container_number}",
            "body": (
                "Dear {recipient_name},\n\n"
                "Container {container_number} has been selected for PHYSICAL INSPECTION.\n"
                "  Location:  {inspection_location}\n  Reference: {zatca_reference}\n\n"
                "Please arrange your customs broker's attendance.\n"
                "Contact: {port_phone}\n\n"
                "Port Operations Centre\n{port_name}"
            ),
        },
        {
            "event_type": "CUSTOMS_INSPECTION", "channel": "SMS", "language": "ar",
            "subject": None,
            "body": (
                "ميناء {port_name}: الحاوية {container_number} مطلوب تفتيشها في "
                "{inspection_location}. للاستفسار: {port_phone}."
            ),
        },
        # ── Container available for pickup ──────────────────────────────────
        {
            "event_type": "CONTAINER_AVAILABLE", "channel": "SMS", "language": "ar",
            "subject": None,
            "body": (
                "ميناء {port_name}: الحاوية {container_number} متاحة للاستلام "
                "من بوابة {gate_number}. صالحة حتى {valid_until}. "
                "للاستفسار: {port_phone}."
            ),
        },
        {
            "event_type": "CONTAINER_AVAILABLE", "channel": "SMS", "language": "en",
            "subject": None,
            "body": (
                "{port_name}: Container {container_number} ready for pickup "
                "at Gate {gate_number}. Valid until {valid_until}."
            ),
        },
        {
            "event_type": "CONTAINER_AVAILABLE", "channel": "WHATSAPP", "language": "ar",
            "subject": None,
            "body": (
                "مرحباً {consignee_name}،\n\n"
                "الحاوية *{container_number}* متاحة للاستلام من {port_name}.\n\n"
                "• البوابة: {gate_number}\n"
                "• صالحة حتى: {valid_until}\n"
                "• بوليصة الشحن: {bl_number}\n\n"
                "للاستفسار: {port_phone}"
            ),
        },
        {
            "event_type": "CONTAINER_AVAILABLE", "channel": "EMAIL", "language": "en",
            "subject": "Container {container_number} Available for Pickup",
            "body": (
                "Dear {consignee_name},\n\n"
                "Container {container_number} (B/L {bl_number}) is available for pickup.\n"
                "  Gate:        {gate_number}\n"
                "  Valid until: {valid_until}\n\n"
                "Present this notification and your delivery order at the gate.\n\n"
                "Port Operations Centre\n{port_name}\nTel: {port_phone}"
            ),
        },
        # ── Delivery order ──────────────────────────────────────────────────
        {
            "event_type": "DELIVERY_ORDER", "channel": "EMAIL", "language": "en",
            "subject": "Delivery Order: Container {container_number} / B/L {bl_number}",
            "body": (
                "Dear {consignee_name},\n\n"
                "Please find attached the Delivery Order for:\n"
                "  Container:    {container_number}\n"
                "  B/L Number:   {bl_number}\n"
                "  Release Date: {release_date}\n"
                "  DO Reference: {do_number}\n\n"
                "Present this document at the port gate to collect your cargo.\n\n"
                "Port Operations Centre\n{port_name}"
            ),
        },
    ]

    for row in rows:
        op.execute(
            sa.text(
                "INSERT INTO notification_templates "
                "(id, event_type, channel, language, subject, body, is_active, "
                "created_at, updated_at) "
                "VALUES (:id, :event_type, :channel, :language, :subject, :body, true, "
                "now(), now())"
            ).bindparams(
                id=str(uuid.uuid4()),
                event_type=row["event_type"],
                channel=row["channel"],
                language=row["language"],
                subject=row.get("subject"),
                body=row["body"],
            )
        )


# =============================================================================
# downgrade
# =============================================================================

def downgrade() -> None:
    op.drop_table("notification_log")
    op.drop_table("notification_templates")
    op.execute("DROP TYPE IF EXISTS notification_status_enum")
    op.execute("DROP TYPE IF EXISTS notification_channel_enum")
