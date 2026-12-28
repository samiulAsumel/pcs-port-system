"""slowapi rate limiter configuration.

Provides a single ``limiter`` instance imported by route files.
Each route applies the appropriate limit via the @limiter.limit() decorator.

Key functions:
  get_remote_address  — standard IP extraction (X-Forwarded-For → client IP)
  _key_by_stakeholder — stakeholder_id from JWT, falls back to IP for unauthenticated
  _key_by_api_key     — X-API-Key header hash, falls back to IP

Rate limits by endpoint:
  /auth/login            5/minute  per IP       (brute-force protection)
  /vessels/*           100/minute  per API key   (system integration clients)
  /containers/{number}  60/minute  per IP        (high-frequency public polling)
  /customs/submit       20/minute  per stakeholder (ZATCA submission throttle)

The existing Redis-backed RateLimiter class in app.dependencies provides a
second, user_id-based layer that runs inside the request pipeline.  slowapi
runs earlier (middleware level) and rejects requests before any DB I/O.
"""

from __future__ import annotations

import hashlib

import structlog
from fastapi import Request
import jwt
from jwt import PyJWTError
from slowapi import Limiter
from slowapi.util import get_remote_address

from app.config import settings

logger = structlog.get_logger(__name__)


def _key_by_api_key(request: Request) -> str:
    """Rate-limit key: SHA-256 of the X-API-Key header, or client IP.

    The key is hashed so the raw API key value is never stored in Redis.
    Falls back to IP address for requests without an API key, ensuring the
    rate limit still applies rather than failing open.
    """
    raw_key = request.headers.get("X-API-Key")
    if raw_key:
        return "apikey:" + hashlib.sha256(raw_key.encode()).hexdigest()[:16]
    # Fall back to IP — prevents unauthenticated callers from bypassing
    # the per-key limit by simply omitting the header.
    return "ip:" + get_remote_address(request)


def _key_by_stakeholder(request: Request) -> str:
    """Rate-limit key: stakeholder_id from JWT, or client IP as fallback.

    Extracting the JWT here (before the route's auth dependency runs) means
    we get per-stakeholder limiting without duplicating the full auth flow.
    Invalid or missing tokens fall back to IP-based limiting.
    """
    auth = request.headers.get("Authorization", "")
    if auth.startswith("Bearer "):
        token = auth.removeprefix("Bearer ").strip()
        try:
            payload = jwt.decode(
                token,
                settings.SECRET_KEY,
                algorithms=[settings.ALGORITHM],
                options={"verify_exp": False},   # just need the claim, not validity
            )
            stakeholder_id = payload.get("stakeholder_id")
            if stakeholder_id:
                return f"stakeholder:{stakeholder_id}"
        except PyJWTError:
            pass
    return "ip:" + get_remote_address(request)


# Central limiter — imported by route files and registered on app.state in main.py
limiter = Limiter(
    key_func=get_remote_address,          # default key; overridden per route
    default_limits=["1000/minute"],       # global safety net
    storage_uri=None,                     # set at startup from settings.REDIS_URL
)

# Named key functions exported for use in @limiter.limit() calls
key_by_api_key     = _key_by_api_key
key_by_stakeholder = _key_by_stakeholder
