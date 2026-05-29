"""Alembic migration environment — async SQLAlchemy / asyncpg.

Online mode (default) creates an asyncpg connection and runs migrations
inside ``connection.run_sync()``.  Offline mode generates raw SQL without
connecting to the database (useful for review / CI diff checks).

``prepend_sys_path = .`` in alembic.ini ensures ``backend/`` is on sys.path
so the ``app`` package is importable from here.
"""

from __future__ import annotations

import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

# ── Alembic config object (gives access to alembic.ini values) ───────────────
config = context.config

# Configure Python logging from alembic.ini [loggers] section
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# ── Database URL + model metadata ────────────────────────────────────────────
# Import settings first so DATABASE_URL is read from .env before any model
# code accesses it.
from app.config import settings  # noqa: E402

# Override the (intentionally blank) sqlalchemy.url in alembic.ini with the
# async URL built from the DATABASE_URL environment variable.
config.set_main_option("sqlalchemy.url", settings.async_database_url)

# Import the package-level __init__ so every ORM model is registered with
# PCSBase.metadata before autogenerate inspects the metadata.
import app.models  # noqa: E402, F401

from app.models.base import PCSBase  # noqa: E402

target_metadata = PCSBase.metadata


# =============================================================================
# Offline mode — generate SQL without a live DB connection
# =============================================================================

def run_migrations_offline() -> None:
    """Generate migration SQL without connecting to the database.

    Useful for:
    - Reviewing what will change before applying
    - Generating SQL for DBA review on production
    - CI drift detection: ``alembic check``
    """
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
        compare_server_default=True,
        # Include schemas so cross-schema FKs are handled correctly
        include_schemas=False,
    )
    with context.begin_transaction():
        context.run_migrations()


# =============================================================================
# Online mode — connect to the DB and run migrations
# =============================================================================

def _do_run_migrations(connection) -> None:
    """Inner function passed to ``connection.run_sync()``."""
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
        compare_server_default=True,
        include_schemas=False,
        # Render enums as native PostgreSQL ENUM types in autogenerate output
        render_item=_render_item,
    )
    with context.begin_transaction():
        context.run_migrations()


def _render_item(type_: str, obj, autogen_context) -> str | bool:
    """Custom render hook — lets autogenerate emit postgresql.ENUM correctly."""
    if type_ == "type" and hasattr(obj, "name") and obj.__class__.__name__ in (
        "Enum", "ENUM"
    ):
        autogen_context.imports.add("from sqlalchemy.dialects import postgresql")
        values = ", ".join(f"'{v}'" for v in obj.enums)
        return f"postgresql.ENUM({values}, name={obj.name!r}, create_type=False)"
    return False


async def _run_async_migrations() -> None:
    # NullPool ensures connections are closed immediately after use — important
    # for migration scripts that run and exit (not long-lived application pools).
    engine = create_async_engine(
        settings.async_database_url,
        poolclass=NullPool,
    )
    async with engine.connect() as connection:
        await connection.run_sync(_do_run_migrations)
    await engine.dispose()


def run_migrations_online() -> None:
    asyncio.run(_run_async_migrations())


# =============================================================================
# Entry point
# =============================================================================

if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
