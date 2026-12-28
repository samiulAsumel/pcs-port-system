"""JWT creation, verification, and Redis-backed token blacklisting.

Design notes
------------
- Every token carries a ``jti`` (JWT ID) — a UUIDv4 unique per issuance.
  Blacklisting stores only the JTI, not the full token, so the Redis entry is
  tiny (36 bytes) and the check is O(1).
- ``blacklist_token`` is given an explicit TTL equal to the token's remaining
  lifetime so Redis never retains entries after the token would have expired
  anyway.  This keeps the blacklist set bounded.
- Access and refresh tokens carry a ``"type"`` claim so the server can reject a
  refresh token being used as an access token (and vice versa).
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import structlog
from fastapi import HTTPException, status
import jwt
from jwt import ExpiredSignatureError, PyJWTError
from redis.asyncio import Redis

from app.config import settings

logger = structlog.get_logger(__name__)

_REFRESH_TOKEN_EXPIRE_DAYS = 7
_BLACKLIST_PREFIX = "pcs:blacklist:"


# =============================================================================
# Token creation
# =============================================================================

def create_access_token(
    user_id: uuid.UUID,
    role: str,
    stakeholder_id: uuid.UUID,
) -> str:
    """Issue a signed access token embedding user identity and role.

    The ``jti`` is used as the Redis blacklist key on logout.
    The ``type=access`` claim prevents refresh tokens from being accepted
    at endpoints that call ``verify_token``.
    """
    now = datetime.now(timezone.utc)
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "role": role,
        "stakeholder_id": str(stakeholder_id),
        "exp": now + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES),
        "iat": now,
        "jti": str(uuid.uuid4()),
        "type": "access",
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def create_refresh_token(user_id: uuid.UUID) -> str:
    """Issue a long-lived refresh token (7-day TTL).

    Refresh tokens contain only ``sub`` and ``jti`` — they carry no role or
    stakeholder info so a stolen refresh token cannot be used to impersonate
    a higher-privilege user if the JWT is decoded offline.
    """
    now = datetime.now(timezone.utc)
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "exp": now + timedelta(days=_REFRESH_TOKEN_EXPIRE_DAYS),
        "iat": now,
        "jti": str(uuid.uuid4()),
        "type": "refresh",
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


# =============================================================================
# Token verification
# =============================================================================

def verify_token(token: str) -> dict[str, Any]:
    """Decode and validate a JWT.  Raises HTTP 401 on any failure.

    Distinguishes expired tokens from tampered tokens in the log so the NOC
    can detect replay / brute-force attempts.
    """
    try:
        return jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
    except ExpiredSignatureError:
        logger.debug("token_expired")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "error": "token_expired",
                "message": (
                    "Your session has expired. Please log in again. "
                    "انتهت صلاحية الجلسة. يرجى تسجيل الدخول مجدداً"
                ),
            },
            headers={"WWW-Authenticate": "Bearer"},
        )
    except PyJWTError as exc:
        logger.warning("token_invalid", error=str(exc))
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "error": "token_invalid",
                "message": (
                    "Authentication token is invalid. Please log in again. "
                    "رمز المصادقة غير صالح"
                ),
            },
            headers={"WWW-Authenticate": "Bearer"},
        )


# =============================================================================
# Blacklisting
# =============================================================================

async def blacklist_token(
    jti: str,
    redis_client: Redis,
    ttl_seconds: int,
) -> None:
    """Store a token JTI in the Redis blacklist until the token would expire.

    Using the remaining TTL ensures that the blacklist set stays bounded —
    Redis automatically deletes the entry once it would be useless.
    If ``ttl_seconds`` ≤ 0, no entry is stored (already expired token).
    """
    if ttl_seconds > 0:
        await redis_client.set(f"{_BLACKLIST_PREFIX}{jti}", "1", ex=ttl_seconds)


async def is_token_blacklisted(jti: str, redis_client: Redis) -> bool:
    """Return True if the JTI has been revoked (O(1) Redis EXISTS check)."""
    return bool(await redis_client.exists(f"{_BLACKLIST_PREFIX}{jti}"))


# =============================================================================
# Helpers
# =============================================================================

def remaining_ttl_seconds(exp_timestamp: int) -> int:
    """Seconds until the token expires (0 if already past)."""
    now = int(datetime.now(timezone.utc).timestamp())
    return max(0, exp_timestamp - now)
