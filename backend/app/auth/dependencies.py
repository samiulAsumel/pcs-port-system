"""FastAPI dependency functions for authentication and authorisation.

This module is the canonical source for ``get_current_user`` and
``require_role``.  ``app/dependencies.py`` re-exports them so existing routers
do not need to change their imports.

Import graph (no cycles):
    app/auth/dependencies.py
        → app.database
        → app.models.user
        → app.models.stakeholder
        → app.auth.jwt_handler
"""

from __future__ import annotations

import hashlib
import uuid
from typing import Optional

import structlog
from fastapi import Depends, HTTPException, Request, Security, status
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer
from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.jwt_handler import is_token_blacklisted, verify_token
from app.database import get_db
from app.models.stakeholder import Stakeholder
from app.models.user import User, UserRole

logger = structlog.get_logger(__name__)

# auto_error=False → we return our own 401, not FastAPI's default 403
_bearer = HTTPBearer(auto_error=False)
_api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)

# Redis key prefixes
_APIKEY_PREFIX = "pcs:apikey:"
_USER_CACHE_PREFIX = "pcs:user_active:"
_USER_CACHE_TTL = 60  # seconds


# =============================================================================
# Infrastructure helpers (self-contained — no import from app/dependencies.py)
# =============================================================================

async def _get_redis(request: Request) -> Redis:
    return request.app.state.redis


async def _get_db(request: Request) -> AsyncSession:
    """Passthrough to get_db for internal use only."""
    async with __import__("app.database", fromlist=["AsyncSessionLocal"]).AsyncSessionLocal() as session:  # noqa: E501
        yield session


def _auth_error(message: str = "Authentication is required.") -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail={
            "error": "invalid_credentials",
            "message": f"{message} / مطلوب المصادقة",
        },
        headers={"WWW-Authenticate": "Bearer"},
    )


# =============================================================================
# Core authentication dependency
# =============================================================================

async def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Security(_bearer),
    db: AsyncSession = Depends(get_db),
    redis: Redis = Depends(_get_redis),
) -> User:
    """Validate the Bearer JWT, check the blacklist, return the active User.

    Steps
    -----
    1. Return 401 if no Bearer token is present.
    2. Decode and cryptographically verify the JWT signature + expiry.
    3. Reject refresh tokens (``type != "access"``).
    4. Check Redis blacklist by JTI (fast O(1) EXISTS call).
    5. Load the User from PostgreSQL; reject if deactivated.

    The Redis user-active cache (key: ``pcs:user_active:{user_id}``) saves a
    DB roundtrip on consecutive requests within 60 seconds by caching the
    boolean active flag.  We still re-fetch the ORM object so downstream code
    can access relationships — but we skip the extra ``is_active`` check.
    """
    if credentials is None:
        raise _auth_error()

    payload = verify_token(credentials.credentials)

    if payload.get("type") != "access":
        raise _auth_error("Refresh tokens cannot be used for API access")

    jti: str | None = payload.get("jti")
    if jti and await is_token_blacklisted(jti, redis):
        raise _auth_error("Token has been revoked. Please log in again")

    try:
        user_id = uuid.UUID(payload["sub"])
    except (KeyError, ValueError):
        raise _auth_error()

    # Fast-path: if we recently cached that this user is *inactive*, skip the DB query.
    active_flag = await redis.get(f"{_USER_CACHE_PREFIX}{user_id}")
    if active_flag == b"0":
        raise _auth_error("Account has been deactivated")

    result = await db.execute(
        select(User).where(User.id == user_id)
    )
    user = result.scalar_one_or_none()

    if user is None:
        raise _auth_error("User account not found")

    if not user.is_active:
        # Cache the inactive flag so subsequent requests fail fast
        await redis.set(f"{_USER_CACHE_PREFIX}{user_id}", "0", ex=_USER_CACHE_TTL)
        raise _auth_error("Account has been deactivated")

    # Optimistically cache active status to avoid redundant DB checks
    await redis.set(f"{_USER_CACHE_PREFIX}{user_id}", "1", ex=_USER_CACHE_TTL)
    return user


# =============================================================================
# Role-based access control
# =============================================================================

def require_role(*allowed_roles: str | UserRole):
    """Dependency factory: permit only users whose role is in *allowed_roles*.

    Usage::

        @router.delete("/{id}")
        async def cancel(user: User = Depends(require_role("ADMIN"))):
            ...

        @router.patch("/{id}/status")
        async def update_status(
            user: User = Depends(require_role(UserRole.OPERATOR, UserRole.ADMIN))
        ):
            ...
    """
    role_values = {
        r.value if isinstance(r, UserRole) else r
        for r in allowed_roles
    }

    async def _check(user: User = Depends(get_current_user)) -> User:
        if user.role.value not in role_values:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={
                    "error": "insufficient_permissions",
                    "message": (
                        f"This operation requires one of: "
                        f"{', '.join(sorted(role_values))}. "
                        f"الصلاحيات غير كافية لهذه العملية"
                    ),
                    "required_roles": sorted(role_values),
                    "current_role": user.role.value,
                },
            )
        return user

    return _check


# Alias used by existing routers imported as `require_roles`
require_roles = require_role


# =============================================================================
# API key dependency (system-to-system: AIS feed, ZATCA webhook)
# =============================================================================

async def get_api_key(
    api_key: Optional[str] = Security(_api_key_header),
    db: AsyncSession = Depends(get_db),
    redis: Redis = Depends(_get_redis),
) -> Stakeholder:
    """Validate an ``X-API-Key`` header and return the owning Stakeholder.

    API keys are stored as SHA-256 hashes in Redis so a Redis breach does not
    expose the plain keys.  The plain key is shown exactly once on generation
    (see ``POST /auth/api-keys``).

    Redis key: ``pcs:apikey:{sha256(plain_key)}`` → stakeholder_id
    """
    if not api_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "error": "missing_api_key",
                "message": "X-API-Key header is required for system integration endpoints.",
            },
        )

    key_hash = hashlib.sha256(api_key.encode("utf-8")).hexdigest()
    stakeholder_id_bytes = await redis.get(f"{_APIKEY_PREFIX}{key_hash}")

    if not stakeholder_id_bytes:
        logger.warning("invalid_api_key_attempt", key_prefix=api_key[:8])
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"error": "invalid_api_key", "message": "API key is invalid or expired."},
        )

    try:
        stakeholder_id = uuid.UUID(
            stakeholder_id_bytes.decode()
            if isinstance(stakeholder_id_bytes, bytes)
            else stakeholder_id_bytes
        )
    except ValueError:
        raise HTTPException(status_code=500, detail={"error": "internal_error"})

    result = await db.execute(
        select(Stakeholder).where(
            Stakeholder.id == stakeholder_id,
            Stakeholder.is_active == True,  # noqa: E712
        )
    )
    stakeholder = result.scalar_one_or_none()
    if stakeholder is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"error": "invalid_api_key", "message": "Stakeholder account is inactive."},
        )

    return stakeholder
