"""Add container_events table

Revision ID: 002
Revises: 001
Create Date: 2026-05-29 00:00:00.000000+00:00

Adds the ``container_events`` table which records every physical status
transition a container makes during its port stay, from vessel discharge
through gate-out and final delivery.

This is separate from ``cargo_items.customs_status`` (ZATCA clearance state).
Physical and customs progress are tracked independently:

  Physical:  MANIFESTED → DISCHARGED → YARD_IN → CUSTOMS_CLEARED
                       → AVAILABLE_FOR_PICKUP → GATE_OUT → DELIVERED
  Customs:   PENDING → CLEARED (→ DUTY_PAID via release order)
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "002"
down_revision = "001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "container_events",
        sa.Column("id",               postgresql.UUID(as_uuid=False), nullable=False),
        sa.Column("container_number", sa.String(11),  nullable=False),
        sa.Column("cargo_item_id",    postgresql.UUID(as_uuid=False), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "MANIFESTED",
                "DISCHARGED",
                "YARD_IN",
                "CUSTOMS_CLEARED",
                "AVAILABLE_FOR_PICKUP",
                "GATE_OUT",
                "DELIVERED",
                name="container_status_enum",
                native_enum=True,
                create_type=True,
            ),
            nullable=False,
        ),
        sa.Column("location",     sa.String(200), nullable=True),
        sa.Column("operator_id",  postgresql.UUID(as_uuid=False), nullable=True),
        sa.Column("notes",        sa.Text(),      nullable=True),
        sa.Column(
            "event_time",
            sa.DateTime(timezone=True),
            nullable=False,
            comment="UTC timestamp when the physical port event occurred",
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("id", name="pk_container_events"),
        sa.ForeignKeyConstraint(
            ["cargo_item_id"],
            ["cargo_items.id"],
            name="fk_container_events_cargo_item",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["operator_id"],
            ["users.id"],
            name="fk_container_events_operator",
            ondelete="SET NULL",
        ),
        comment=(
            "Physical port-status history for individual containers. "
            "One row per status transition. Current status = latest row per cargo_item_id. "
            "Kafka topic: container.releases."
        ),
    )

    # ── Indexes ───────────────────────────────────────────────────────────────

    # Fast gate query: "show me everything for TCKU3953430"
    op.create_index(
        "ix_container_events_container_number",
        "container_events",
        ["container_number"],
    )
    # Service-layer: load all events for a cargo item
    op.create_index(
        "ix_container_events_cargo_item_id",
        "container_events",
        ["cargo_item_id"],
    )
    # Terminal dashboard: list all containers by current phase
    op.create_index(
        "ix_container_events_status",
        "container_events",
        ["status"],
    )
    # Composite: used by the "latest event per cargo_item" subquery
    op.create_index(
        "ix_container_events_cargo_item_time",
        "container_events",
        ["cargo_item_id", "event_time"],
    )

    op.execute(
        "COMMENT ON TABLE container_events IS "
        "'Physical status events for port containers. "
        "Separate from ZATCA customs clearance (cargo_items.customs_status). "
        "Lifecycle: MANIFESTED → DISCHARGED → YARD_IN → CUSTOMS_CLEARED "
        "→ AVAILABLE_FOR_PICKUP → GATE_OUT → DELIVERED.'"
    )


def downgrade() -> None:
    op.drop_table("container_events")
    op.execute("DROP TYPE IF EXISTS container_status_enum")
