"""Shared FastAPI dependencies used across all PCS routers.

``get_current_user`` and ``require_roles`` are now defined in
``app/auth/dependencies.py`` (canonical) and re-exported here so existing
routers that import from ``app.dependencies`` do not need to change.

Provides:
- get_redis         — Redis client from app.state
- get_kafka         — Kafka producer from app.state
- get_current_user  — JWT → User (re-exported from app.auth.dependencies)
- require_roles     — Role-based access control factory (alias of require_role)
- RateLimiter       — Fixed-window Redis rate limiter
"""

from __future__ import annotations

import time

import structlog
from aiokafka import AIOKafkaProducer
from fastapi import Depends, HTTPException, Request, status
from redis.asyncio import Redis

from app.auth.dependencies import (  # noqa: F401  (re-exported)
    get_api_key,
    get_current_user,
    require_role,
    require_roles,
)
from app.models.user import User

logger = structlog.get_logger(__name__)


# =============================================================================
# Infrastructure dependencies
# =============================================================================

async def get_redis(request: Request) -> Redis:
    """Return the shared Redis client from application state."""
    return request.app.state.redis


async def get_kafka(request: Request) -> AIOKafkaProducer:
    """Return the shared Kafka producer from application state."""
    return request.app.state.kafka_producer


# =============================================================================
# Rate limiting
# =============================================================================

class RateLimiter:
    """Fixed-window rate limiter backed by Redis INCR.

    Key: ``pcs:rate:{user_id}:{window_epoch}``

    For a 100 req/min limit, port API traffic will never get close during
    normal operations; the limit guards against runaway integration scripts.
    """

    def __init__(self, max_requests: int = 100, window_seconds: int = 60) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds

    async def __call__(
        self,
        request: Request,
        redis: Redis = Depends(get_redis),
        current_user: User = Depends(get_current_user),
    ) -> None:
        window = int(time.time()) // self.window_seconds
        key = f"pcs:rate:{current_user.id}:{window}"

        count: int = await redis.incr(key)
        if count == 1:
            await redis.expire(key, self.window_seconds)

        if count > self.max_requests:
            logger.warning(
                "rate_limit_exceeded",
                user_id=str(current_user.id),
                path=request.url.path,
                count=count,
            )
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail={
                    "error": "rate_limit_exceeded",
                    "message": (
                        f"Rate limit of {self.max_requests} requests per "
                        f"{self.window_seconds}s exceeded. "
                        "تجاوزت الحد المسموح به من الطلبات"
                    ),
                    "retry_after_seconds": self.window_seconds,
                },
                headers={"Retry-After": str(self.window_seconds)},
            )
