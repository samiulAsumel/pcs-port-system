from __future__ import annotations

from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from app.config import settings

engine = create_async_engine(
    settings.async_database_url,
    # min 5 idle connections kept in the pool; up to 15 additional on demand
    # → maximum simultaneous connections = 20, leaving headroom below RDS
    # max_connections=500 (see infrastructure/rds/main.tf parameter group)
    pool_size=5,
    max_overflow=15,
    pool_pre_ping=True,    # discard stale connections before handing them out
    pool_recycle=3600,     # force-recycle connections after 1 hour
    echo=settings.ENVIRONMENT == "development",
)

AsyncSessionLocal = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autocommit=False,
    autoflush=False,
)


class Base(DeclarativeBase):
    pass


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency that yields a database session per request.

    Commits on clean exit; rolls back and re-raises on any exception.
    Usage:
        async def my_route(db: AsyncSession = Depends(get_db)): ...
    """
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
