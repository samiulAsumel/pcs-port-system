"""Add origin_country to cargo_items.

The ZATCA Fasah API requires the country of origin on every cargo line item
for customs duty calculation.  Previously the integration used the placeholder
value "XX" (ISO 3166-1 alpha-2 unknown) because the column did not exist.
This migration adds the column with "XX" as the server default so existing
rows remain valid and no application code change is needed before the
migration runs.

Revision ID: 004
Revises    : 003
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

# revision identifiers
revision      = "004"
down_revision = "003"
branch_labels = None
depends_on    = None


def upgrade() -> None:
    # Add origin_country as nullable first so the statement completes
    # instantly on large tables (no full-table rewrite).
    op.add_column(
        "cargo_items",
        sa.Column(
            "origin_country",
            sa.String(2),
            nullable=True,
            comment="ISO 3166-1 alpha-2 country of origin (required by ZATCA Fasah)",
        ),
    )

    # Back-fill existing rows with the placeholder value.
    op.execute("UPDATE cargo_items SET origin_country = 'XX' WHERE origin_country IS NULL")

    # Now tighten to NOT NULL with a server default so future INSERTs that
    # omit the column still produce a valid row.
    op.alter_column("cargo_items", "origin_country", nullable=False, server_default="XX")


def downgrade() -> None:
    op.drop_column("cargo_items", "origin_country")
