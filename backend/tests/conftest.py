"""Shared pytest fixtures for the PCS backend test suite.

Strategy
--------
- Pure-function tests (password_handler, jwt_handler) use no fixtures.
- Endpoint tests use a minimal FastAPI app that includes only the auth router,
  with ``get_db`` and ``get_redis`` overridden to return async mocks.
- This avoids the lifespan startup (DB/Redis/Kafka connections) entirely.
"""

from __future__ import annotations

import os
import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

# Set required env vars before any app import so pydantic-settings validates
os.environ.setdefault("DATABASE_URL", "postgresql://pcs:test@localhost/pcs_test")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/0")
os.environ.setdefault("KAFKA_BROKERS", "localhost:9092")
os.environ.setdefault("KAFKA_USERNAME", "test_user")
os.environ.setdefault("KAFKA_PASSWORD", "test_pass")
os.environ.setdefault("SECRET_KEY", "x" * 64)
os.environ.setdefault("ENVIRONMENT", "development")

from app.auth.password_handler import hash_password  # noqa: E402
from app.database import get_db  # noqa: E402
from app.dependencies import get_redis  # noqa: E402
from app.models.stakeholder import Stakeholder, StakeholderType  # noqa: E402
from app.models.user import User, UserRole  # noqa: E402
from app.routers.auth import router as auth_router  # noqa: E402


# =============================================================================
# Reusable mock objects
# =============================================================================

@pytest.fixture()
def stakeholder_id() -> uuid.UUID:
    return uuid.UUID("11000000-0000-0000-0000-000000000001")


@pytest.fixture()
def user_id() -> uuid.UUID:
    return uuid.UUID("22000000-0000-0000-0000-000000000001")


@pytest.fixture()
def test_password() -> str:
    return "PortP@ss2024!"


@pytest.fixture()
def test_user(user_id: uuid.UUID, stakeholder_id: uuid.UUID, test_password: str) -> User:
    """An in-memory User ORM object (no DB session required)."""
    user = User.__new__(User)
    user.id = user_id
    user.stakeholder_id = stakeholder_id
    user.username = "test_agent"
    user.email = "agent@orient-star.sa"
    user.hashed_password = hash_password(test_password)
    user.role = UserRole.AGENT
    user.is_active = True
    user.last_login = None
    user.created_at = datetime.now(timezone.utc)
    user.updated_at = datetime.now(timezone.utc)
    return user


@pytest.fixture()
def test_stakeholder(stakeholder_id: uuid.UUID) -> Stakeholder:
    s = Stakeholder.__new__(Stakeholder)
    s.id = stakeholder_id
    s.name = "Orient Star Shipping Co. LLC"
    s.stakeholder_type = StakeholderType.SHIPPING_LINE
    s.license_number = "SA-SL-2019-001"
    s.email = "ops@orient-star.sa"
    s.phone = "+966-12-4441000"
    s.address = "Jeddah Port"
    s.country = "SA"
    s.is_active = True
    s.approved_at = datetime.now(timezone.utc)
    s.approved_by = None
    s.created_at = datetime.now(timezone.utc)
    s.updated_at = datetime.now(timezone.utc)
    return s


# =============================================================================
# Async mock infrastructure
# =============================================================================

@pytest.fixture()
def mock_redis() -> AsyncMock:
    """Redis client where every command returns a sensible default."""
    redis = AsyncMock()
    redis.get.return_value = None       # no cache entries by default
    redis.set.return_value = True
    redis.incr.return_value = 1
    redis.expire.return_value = True
    redis.delete.return_value = 1
    redis.exists.return_value = 0       # nothing blacklisted
    redis.ttl.return_value = -2         # key does not exist
    return redis


@pytest.fixture()
def mock_db_session() -> AsyncMock:
    """SQLAlchemy async session that returns nothing by default."""
    session = AsyncMock()
    session.execute.return_value = MagicMock(scalar_one_or_none=MagicMock(return_value=None))
    session.flush.return_value = None
    session.commit.return_value = None
    session.rollback.return_value = None
    return session


# =============================================================================
# Minimal test FastAPI app
# =============================================================================

@pytest.fixture()
def auth_app(mock_db_session: AsyncMock, mock_redis: AsyncMock) -> FastAPI:
    """FastAPI app with only the auth router and mocked DB/Redis."""
    app = FastAPI()
    app.include_router(auth_router, prefix="/api/v1/auth")

    async def _override_db():
        yield mock_db_session

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_redis] = lambda: mock_redis
    return app


@pytest.fixture()
async def async_client(auth_app: FastAPI) -> AsyncClient:
    """Async HTTP client wired to the test auth app."""
    async with AsyncClient(
        transport=ASGITransport(app=auth_app), base_url="http://test"
    ) as client:
        yield client
