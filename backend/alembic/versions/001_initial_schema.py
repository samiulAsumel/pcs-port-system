"""Initial schema — all PCS tables

Revision ID: 001
Revises:
Create Date: 2024-01-15 08:00:00.000000+00:00

Creates (in dependency order):
  1. stakeholders           — registered port community organisations
  2. users                  — portal accounts per stakeholder
  3. FK stakeholders.approved_by → users.id  (deferred — use_alter)
  4. vessel_calls           — pre-arrival notifications and port call lifecycle
  5. cargo_manifests        — master cargo declarations per vessel call
  6. cargo_items            — individual containers / cargo lots per manifest

All UUID primary keys use the native PostgreSQL ``uuid`` type.
All timestamps are ``timestamp with time zone`` (UTC stored internally).
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers
revision = "001"
down_revision = None
branch_labels = None
depends_on = None


# =============================================================================
# Helpers — define enums here so upgrade/downgrade share the same objects
# =============================================================================

def _e(*values: str, name: str) -> sa.Enum:
    """Convenience wrapper for a named PostgreSQL ENUM column type."""
    return sa.Enum(*values, name=name, native_enum=True, create_type=True)


# =============================================================================
# upgrade
# =============================================================================

def upgrade() -> None:

    # ── 1. stakeholders ───────────────────────────────────────────────────────
    # The approved_by FK (→ users.id) is added AFTER users is created to break
    # the circular dependency.  The column is created as a plain uuid here.
    op.create_table(
        "stakeholders",
        sa.Column("id",               postgresql.UUID(as_uuid=False), nullable=False),
        sa.Column("name",             sa.String(200),  nullable=False),
        sa.Column(
            "stakeholder_type",
            _e(
                "SHIPPING_LINE", "FREIGHT_FORWARDER", "CUSTOMS_BROKER",
                "TRUCKING_COMPANY", "SURVEYOR", "PORT_AUTHORITY", "BANK",
                name="stakeholder_type_enum",
            ),
            nullable=False,
        ),
        sa.Column("license_number",   sa.String(50),   nullable=False),
        sa.Column("email",            sa.String(255),  nullable=False),
        sa.Column("phone",            sa.String(30),   nullable=False),
        sa.Column("address",          sa.String(500),  nullable=False),
        sa.Column("country",          sa.String(2),    nullable=False),
        sa.Column("is_active",        sa.Boolean(),    nullable=False, server_default=sa.text("true")),
        sa.Column("approved_at",      sa.DateTime(timezone=True), nullable=True),
        # Plain UUID — FK to users.id added below after users table exists
        sa.Column("approved_by",      postgresql.UUID(as_uuid=False), nullable=True),
        sa.Column("created_at",       sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at",       sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.PrimaryKeyConstraint("id", name="pk_stakeholders"),
        sa.UniqueConstraint("license_number", name="uq_stakeholders_license_number"),
    )

    # ── 2. users ──────────────────────────────────────────────────────────────
    op.create_table(
        "users",
        sa.Column("id",               postgresql.UUID(as_uuid=False), nullable=False),
        sa.Column("stakeholder_id",   postgresql.UUID(as_uuid=False), nullable=False),
        sa.Column("username",         sa.String(50),   nullable=False),
        sa.Column("email",            sa.String(255),  nullable=False),
        sa.Column("hashed_password",  sa.String(255),  nullable=False),
        sa.Column(
            "role",
            _e(
                "ADMIN", "AGENT", "OPERATOR", "VIEWER", "CUSTOMS_OFFICER",
                name="user_role_enum",
            ),
            nullable=False,
        ),
        sa.Column("is_active",        sa.Boolean(),    nullable=False, server_default=sa.text("true")),
        sa.Column("last_login",       sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at",       sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at",       sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.PrimaryKeyConstraint("id", name="pk_users"),
        sa.UniqueConstraint("username", name="uq_users_username"),
        sa.UniqueConstraint("email",    name="uq_users_email"),
        sa.ForeignKeyConstraint(
            ["stakeholder_id"], ["stakeholders.id"],
            name="fk_users_stakeholder_id",
            ondelete="RESTRICT",
        ),
    )

    # ── 3. Deferred / circular FK  stakeholders.approved_by → users.id ───────
    # This FK was modelled with use_alter=True because neither table can
    # reference the other during CREATE TABLE.  We add it here via ALTER TABLE.
    op.create_foreign_key(
        "fk_stakeholders_approved_by_user",
        source_table="stakeholders",
        referent_table="users",
        local_cols=["approved_by"],
        remote_cols=["id"],
        ondelete="SET NULL",
    )

    # ── 4. vessel_calls ───────────────────────────────────────────────────────
    op.create_table(
        "vessel_calls",
        sa.Column("id",               postgresql.UUID(as_uuid=False), nullable=False),
        sa.Column("imo_number",       sa.String(7),    nullable=False),
        sa.Column("vessel_name",      sa.String(100),  nullable=False),
        sa.Column(
            "vessel_type",
            _e(
                "CONTAINER", "BULK", "TANKER", "RORO", "GENERAL_CARGO", "PASSENGER",
                name="vessel_type_enum",
            ),
            nullable=False,
        ),
        sa.Column("flag_state",       sa.String(2),    nullable=False),
        sa.Column("loa",              sa.Numeric(precision=7,  scale=2), nullable=False),
        sa.Column("beam",             sa.Numeric(precision=5,  scale=2), nullable=False),
        sa.Column("draft_max",        sa.Numeric(precision=5,  scale=2), nullable=False),
        sa.Column("draft_arrival",    sa.Numeric(precision=5,  scale=2), nullable=False),
        sa.Column("gross_tonnage",    sa.Integer(),    nullable=False),
        sa.Column("net_tonnage",      sa.Integer(),    nullable=False),
        sa.Column("shipping_agent_id", postgresql.UUID(as_uuid=False), nullable=False),
        sa.Column("eta",              sa.DateTime(timezone=True), nullable=False),
        sa.Column("ata",              sa.DateTime(timezone=True), nullable=True),
        sa.Column("etd",              sa.DateTime(timezone=True), nullable=False),
        sa.Column("atd",              sa.DateTime(timezone=True), nullable=True),
        sa.Column("berth_assigned",   sa.String(20),   nullable=True),
        sa.Column(
            "status",
            _e(
                "EXPECTED", "AT_ANCHORAGE", "BERTHED", "DEPARTED", "CANCELLED",
                name="vessel_status_enum",
            ),
            nullable=False,
            server_default=sa.text("'EXPECTED'"),
        ),
        sa.Column("voyage_number",    sa.String(20),   nullable=False),
        sa.Column("last_port",        sa.String(100),  nullable=False),
        sa.Column("next_port",        sa.String(100),  nullable=False),
        sa.Column(
            "purpose",
            _e(
                "IMPORT", "EXPORT", "TRANSIT", "BUNKERING", "REPAIR",
                name="vessel_purpose_enum",
            ),
            nullable=False,
        ),
        sa.Column("created_at",       sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at",       sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.PrimaryKeyConstraint("id", name="pk_vessel_calls"),
        sa.ForeignKeyConstraint(
            ["shipping_agent_id"], ["stakeholders.id"],
            name="fk_vessel_calls_shipping_agent",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            r"imo_number ~ '^[0-9]{7}$'",
            name="ck_vessel_calls_imo_format",
        ),
        sa.CheckConstraint(
            "length(flag_state) = 2",
            name="ck_vessel_calls_flag_state_length",
        ),
        sa.CheckConstraint(
            "draft_arrival <= draft_max",
            name="ck_vessel_calls_arrival_draft_within_max",
        ),
    )

    # ── 5. cargo_manifests ────────────────────────────────────────────────────
    op.create_table(
        "cargo_manifests",
        sa.Column("id",               postgresql.UUID(as_uuid=False), nullable=False),
        sa.Column("vessel_call_id",   postgresql.UUID(as_uuid=False), nullable=False),
        sa.Column("manifest_number",  sa.String(50),   nullable=False),
        sa.Column("total_containers", sa.Integer(),    nullable=False),
        sa.Column("total_weight_mt",  sa.Numeric(precision=12, scale=3), nullable=False),
        sa.Column(
            "submission_method",
            _e("PORTAL", "API", "EDI", "EMAIL_LEGACY", name="submission_method_enum"),
            nullable=False,
        ),
        sa.Column(
            "submission_status",
            _e("DRAFT", "SUBMITTED", "ACCEPTED", "REJECTED", name="submission_status_enum"),
            nullable=False,
            server_default=sa.text("'DRAFT'"),
        ),
        sa.Column(
            "customs_status",
            _e(
                "PENDING", "CLEARED", "HELD", "INSPECTION",
                name="manifest_customs_status_enum",
            ),
            nullable=False,
            server_default=sa.text("'PENDING'"),
        ),
        sa.Column("submitted_by",     postgresql.UUID(as_uuid=False), nullable=False),
        sa.Column("submitted_at",     sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at",       sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at",       sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.PrimaryKeyConstraint("id", name="pk_cargo_manifests"),
        sa.UniqueConstraint("manifest_number", name="uq_cargo_manifests_manifest_number"),
        sa.ForeignKeyConstraint(
            ["vessel_call_id"], ["vessel_calls.id"],
            name="fk_cargo_manifests_vessel_call",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["submitted_by"], ["stakeholders.id"],
            name="fk_cargo_manifests_submitted_by",
            ondelete="RESTRICT",
        ),
    )

    # ── 6. cargo_items ────────────────────────────────────────────────────────
    op.create_table(
        "cargo_items",
        sa.Column("id",                     postgresql.UUID(as_uuid=False), nullable=False),
        sa.Column("manifest_id",            postgresql.UUID(as_uuid=False), nullable=False),
        sa.Column("container_number",       sa.String(11),  nullable=False),
        sa.Column(
            "container_size",
            _e(
                "20GP", "40GP", "40HC", "45HC", "20OT", "40OT", "20FR", "40FR",
                name="container_size_enum",
            ),
            nullable=False,
        ),
        sa.Column(
            "cargo_type",
            _e(
                "GENERAL", "DANGEROUS", "REEFER", "OUT_OF_GAUGE", "LIQUID_BULK",
                name="cargo_type_enum",
            ),
            nullable=False,
        ),
        sa.Column("commodity_description",  sa.String(500), nullable=False),
        sa.Column("hs_code",                sa.String(10),  nullable=False),
        sa.Column("weight_kg",              sa.Numeric(precision=12, scale=3), nullable=False),
        sa.Column("volume_cbm",             sa.Numeric(precision=8,  scale=3), nullable=False),
        sa.Column("shipper_name",           sa.String(200), nullable=False),
        sa.Column("consignee_name",         sa.String(200), nullable=False),
        sa.Column("bill_of_lading_number",  sa.String(50),  nullable=False),
        sa.Column("seal_number",            sa.String(20),  nullable=False),
        sa.Column("imdg_class",             sa.String(10),  nullable=True),
        sa.Column("un_number",              sa.String(6),   nullable=True),
        sa.Column("reefer_temp_celsius",    sa.Numeric(precision=5, scale=2), nullable=True),
        sa.Column(
            "customs_status",
            _e(
                "PENDING", "CLEARED", "HELD", "DUTY_PAID",
                name="item_customs_status_enum",
            ),
            nullable=False,
            server_default=sa.text("'PENDING'"),
        ),
        sa.Column("created_at",             sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at",             sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.PrimaryKeyConstraint("id", name="pk_cargo_items"),
        sa.ForeignKeyConstraint(
            ["manifest_id"], ["cargo_manifests.id"],
            name="fk_cargo_items_manifest",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            r"container_number ~ '^[A-Z]{4}[0-9]{7}$'",
            name="ck_cargo_items_container_number_iso6346",
        ),
        sa.CheckConstraint(
            r"hs_code ~ '^[0-9]{6,10}$'",
            name="ck_cargo_items_hs_code_format",
        ),
        sa.CheckConstraint("weight_kg > 0",  name="ck_cargo_items_weight_positive"),
        sa.CheckConstraint("volume_cbm > 0", name="ck_cargo_items_volume_positive"),
    )

    # ── Indexes ───────────────────────────────────────────────────────────────

    # stakeholders
    op.create_index("ix_stakeholders_license_number", "stakeholders", ["license_number"])
    op.create_index("ix_stakeholders_type",           "stakeholders", ["stakeholder_type"])
    op.create_index("ix_stakeholders_is_active",      "stakeholders", ["is_active"])

    # users
    op.create_index("ix_users_username",       "users", ["username"])
    op.create_index("ix_users_email",          "users", ["email"])
    op.create_index("ix_users_stakeholder_id", "users", ["stakeholder_id"])
    op.create_index("ix_users_role",           "users", ["role"])
    op.create_index("ix_users_is_active",      "users", ["is_active"])

    # vessel_calls — critical for berth planner dashboard and AIS feed updates
    op.create_index("ix_vessel_calls_imo_number",   "vessel_calls", ["imo_number"])
    op.create_index("ix_vessel_calls_status",       "vessel_calls", ["status"])
    op.create_index("ix_vessel_calls_eta",          "vessel_calls", ["eta"])
    op.create_index("ix_vessel_calls_agent",        "vessel_calls", ["shipping_agent_id"])
    op.create_index(                                  # composite: agent's active calls
        "ix_vessel_calls_agent_status",
        "vessel_calls",
        ["shipping_agent_id", "status"],
    )

    # cargo_manifests
    op.create_index("ix_cargo_manifests_manifest_number", "cargo_manifests", ["manifest_number"])
    op.create_index("ix_cargo_manifests_vessel_call_id",  "cargo_manifests", ["vessel_call_id"])
    op.create_index("ix_cargo_manifests_submitted_by",    "cargo_manifests", ["submitted_by"])
    op.create_index("ix_cargo_manifests_customs_status",  "cargo_manifests", ["customs_status"])
    op.create_index(                                       # composite: vessel pending clearance
        "ix_cargo_manifests_vessel_customs",
        "cargo_manifests",
        ["vessel_call_id", "customs_status"],
    )

    # cargo_items
    op.create_index("ix_cargo_items_container_number",  "cargo_items", ["container_number"])
    op.create_index("ix_cargo_items_manifest_id",       "cargo_items", ["manifest_id"])
    op.create_index("ix_cargo_items_bill_of_lading",    "cargo_items", ["bill_of_lading_number"])
    op.create_index("ix_cargo_items_customs_status",    "cargo_items", ["customs_status"])
    op.create_index("ix_cargo_items_cargo_type",        "cargo_items", ["cargo_type"])
    op.create_index(                                     # composite: items pending release in manifest
        "ix_cargo_items_manifest_customs",
        "cargo_items",
        ["manifest_id", "customs_status"],
    )

    # ── Table comments (visible in psql \d+ and PgAdmin) ─────────────────────
    op.execute(
        "COMMENT ON TABLE stakeholders IS "
        "'Organisations registered to operate in the port community. "
        "All portal access is scoped to a stakeholder. "
        "Compliance: Saudi PDPL, NCA ECC-1.'"
    )
    op.execute(
        "COMMENT ON TABLE users IS "
        "'Portal accounts for individuals within a stakeholder organisation. "
        "Authenticated via JWT; authorised by role enum.'"
    )
    op.execute(
        "COMMENT ON TABLE vessel_calls IS "
        "'One row per vessel port call, covering the full lifecycle from "
        "EXPECTED pre-arrival notification through BERTHED operations to DEPARTED. "
        "Kafka topic: vessel.arrivals.'"
    )
    op.execute(
        "COMMENT ON TABLE cargo_manifests IS "
        "'Master cargo declarations submitted 24-48 hours before vessel arrival "
        "as required by Saudi Customs law. Forwarded to ZATCA after PCS acceptance. "
        "Kafka topic: cargo.manifests.'"
    )
    op.execute(
        "COMMENT ON TABLE cargo_items IS "
        "'Individual containers or cargo lots within a manifest. "
        "Container numbers follow ISO 6346. "
        "Dangerous goods require IMDG class and UN number. "
        "Kafka message key: bill_of_lading_number.'"
    )


# =============================================================================
# downgrade — reverse order, explicit enum drops
# =============================================================================

def downgrade() -> None:

    # Drop leaf tables first, then parents, then the circular FK, then roots

    op.drop_table("cargo_items")
    op.drop_table("cargo_manifests")
    op.drop_table("vessel_calls")

    # Drop the circular FK before dropping users (it references users.id)
    op.drop_constraint(
        "fk_stakeholders_approved_by_user",
        "stakeholders",
        type_="foreignkey",
    )

    op.drop_table("users")
    op.drop_table("stakeholders")

    # PostgreSQL keeps enum types alive after their column tables are dropped.
    # Drop in reverse creation order to avoid any residual dependencies.
    for enum_name in (
        "item_customs_status_enum",
        "cargo_type_enum",
        "container_size_enum",
        "manifest_customs_status_enum",
        "submission_status_enum",
        "submission_method_enum",
        "vessel_purpose_enum",
        "vessel_status_enum",
        "vessel_type_enum",
        "user_role_enum",
        "stakeholder_type_enum",
    ):
        op.execute(f"DROP TYPE IF EXISTS {enum_name}")
