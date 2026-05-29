# =============================================================================
# PCS Backend — Database management targets
# Run all commands from the backend/ directory.
#
# Prerequisites:
#   pip install -r requirements.txt      (installs alembic, sqlalchemy, etc.)
#   cp .env.example .env && edit .env    (set DATABASE_URL and other secrets)
#
# The -include directive loads .env automatically.  Values containing spaces
# or shell-special characters must be quoted in .env (KEY="value with space").
# =============================================================================

-include .env
export

PYTHON     := python
ALEMBIC    := alembic
SCRIPTS    := scripts

.DEFAULT_GOAL := help

.PHONY: help \
        migrate-create migrate-up migrate-down \
        migrate-history migrate-current migrate-check \
        seed

# ── Help ──────────────────────────────────────────────────────────────────────

help:
	@echo ""
	@echo "  PCS Database — Alembic migration targets"
	@echo "  ────────────────────────────────────────────────────────"
	@echo "  make migrate-create name=\"description\"   Generate new migration (autogenerate)"
	@echo "  make migrate-up                           Apply all pending migrations"
	@echo "  make migrate-down                         Rollback the last migration"
	@echo "  make migrate-history                      Show full migration history"
	@echo "  make migrate-current                      Show current applied revision"
	@echo "  make migrate-check                        Fail if pending migrations exist (CI)"
	@echo "  make seed                                 Load development seed data"
	@echo ""
	@echo "  First-time setup:"
	@echo "    1. cp .env.example .env && edit .env"
	@echo "    2. make migrate-up"
	@echo "    3. make seed"
	@echo ""

# ── Migrations ────────────────────────────────────────────────────────────────

migrate-create:
	@test -n "$(name)" || \
		(echo "ERROR: name= is required.  Example: make migrate-create name='add_berth_table'" && exit 1)
	$(ALEMBIC) revision --autogenerate -m "$(name)"

migrate-up:
	$(ALEMBIC) upgrade head

migrate-down:
	$(ALEMBIC) downgrade -1

migrate-history:
	$(ALEMBIC) history --verbose

migrate-current:
	$(ALEMBIC) current

# Exits non-zero if autogenerate would produce changes — useful in CI to catch
# models that changed without a matching migration.
migrate-check:
	$(ALEMBIC) check

# ── Development seed data ─────────────────────────────────────────────────────

seed:
	@test "$(ENVIRONMENT)" != "production" || \
		(echo "ERROR: Refusing to run seed in production." && exit 1)
	$(PYTHON) $(SCRIPTS)/seed_dev_data.py
