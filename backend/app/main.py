from __future__ import annotations

import logging
import sys
import uuid
from contextlib import asynccontextmanager
from typing import Any

import redis.asyncio as aioredis
import structlog
from aiokafka import AIOKafkaProducer
from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from sqlalchemy import text
from starlette.middleware.base import BaseHTTPMiddleware

from app.config import settings
from app.database import engine
from app.metrics import setup_metrics
from app.middleware import InputSanitizerMiddleware, SecurityHeadersMiddleware
from app.rate_limiting import limiter
from app.routers import auth, cargo, containers, customs, vessels
from app.tasks.notification_consumer import (
    start_notification_consumer,
    stop_notification_consumer,
)

# =============================================================================
# Logging
# JSON lines in production (CloudWatch Logs Insights compatible).
# Human-readable colour output in development.
# =============================================================================

def _configure_logging() -> None:
    logging.basicConfig(
        format="%(message)s",
        stream=sys.stdout,
        level=getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO),
    )
    renderer = (
        structlog.processors.JSONRenderer()
        if settings.ENVIRONMENT == "production"
        else structlog.dev.ConsoleRenderer()
    )
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.stdlib.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            renderer,
        ],
        wrapper_class=structlog.make_filtering_bound_logger(
            getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO)
        ),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )


_configure_logging()
logger = structlog.get_logger(__name__)

# =============================================================================
# OpenAPI tag descriptions — appear in /docs before each section
# =============================================================================

_TAGS: list[dict[str, str]] = [
    {
        "name": "health",
        "description": "Liveness and readiness probes for Kubernetes and load balancer health checks.",
    },
    {
        "name": "auth",
        "description": (
            "Authentication for port stakeholders: shipping lines, freight forwarders, "
            "customs officers, and port authority staff. Issues and refreshes JWT tokens."
        ),
    },
    {
        "name": "vessels",
        "description": (
            "Vessel arrival/departure tracking, berth allocation, and AIS feed integration. "
            "Covers the full vessel call lifecycle from ETA notification to departure."
        ),
    },
    {
        "name": "cargo",
        "description": (
            "Cargo manifest submission, amendment, and ZATCA customs clearance status. "
            "Shipping lines submit manifests 24–48 hours before vessel arrival as required "
            "by Saudi Customs."
        ),
    },
    {
        "name": "containers",
        "description": (
            "Container-level tracking from manifest submission through customs clearance, "
            "release order issuance, and gate-out delivery confirmation."
        ),
    },
    {
        "name": "customs",
        "description": (
            "ZATCA Fasah Single Window integration: submit cargo declarations, "
            "track customs clearance status, receive push callbacks, and manage holds. "
            "All interactions comply with Saudi Customs law and ZATCA API specifications."
        ),
    },
]

# =============================================================================
# Lifespan — startup checks and graceful shutdown
# =============================================================================

@asynccontextmanager
async def lifespan(app: FastAPI):  # type: ignore[type-arg]
    _log = structlog.get_logger("pcs.startup")
    _log.info("starting", environment=settings.ENVIRONMENT)

    # 1. Database — fail fast if PostgreSQL is unreachable
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        _log.info("database_ok")
    except Exception as exc:
        _log.error("database_failed", error=str(exc))
        raise RuntimeError("Database is unreachable at startup") from exc

    # 2. Redis — used for sessions, AIS position cache, and rate limiting.
    # Wire the slowapi limiter to the same Redis instance.
    try:
        redis_client: aioredis.Redis = aioredis.from_url(
            settings.REDIS_URL,
            encoding="utf-8",
            decode_responses=True,
        )
        await redis_client.ping()
        app.state.redis = redis_client
        # Point slowapi at Redis so per-IP / per-stakeholder limits survive pod restarts
        limiter._storage_uri = settings.REDIS_URL  # type: ignore[attr-defined]
        _log.info("redis_ok")
    except Exception as exc:
        _log.error("redis_failed", error=str(exc))
        raise RuntimeError("Redis is unreachable at startup") from exc

    # 3. Kafka — event backbone for vessel, cargo, customs, and gate events
    try:
        kafka_producer = AIOKafkaProducer(
            bootstrap_servers=settings.kafka_brokers_list,
            security_protocol=settings.KAFKA_SECURITY_PROTOCOL,
            sasl_mechanism=settings.KAFKA_SASL_MECHANISM,
            sasl_plain_username=settings.KAFKA_USERNAME,
            sasl_plain_password=settings.KAFKA_PASSWORD,
        )
        await kafka_producer.start()
        app.state.kafka_producer = kafka_producer
        _log.info("kafka_ok", brokers=settings.KAFKA_BROKERS)
    except Exception as exc:
        _log.error("kafka_failed", error=str(exc))
        raise RuntimeError("Kafka is unreachable at startup") from exc

    # 4. Notification consumer — Kafka background task
    start_notification_consumer(app)
    _log.info("notification_consumer_started")

    _log.info("ready")
    yield

    # ── Graceful shutdown ────────────────────────────────────────────────────
    _log.info("shutting_down")

    await stop_notification_consumer(app)

    if hasattr(app.state, "kafka_producer"):
        await app.state.kafka_producer.stop()
        _log.info("kafka_stopped")

    if hasattr(app.state, "redis"):
        await app.state.redis.aclose()
        _log.info("redis_closed")

    await engine.dispose()
    _log.info("stopped")


# =============================================================================
# Application
# =============================================================================

app = FastAPI(
    title="Port Community System API",
    description=(
        "Central integration hub for Saudi seaport operations. "
        "Connects shipping lines, freight forwarders, ZATCA customs authority, "
        "and port authority staff through a single secure API."
    ),
    version="1.0.0",
    openapi_tags=_TAGS,
    lifespan=lifespan,
    # Disable automatic server-error details in production — the unhandled
    # exception handler below returns a safe generic message instead.
    docs_url=None if settings.ENVIRONMENT == "production" else "/docs",
    redoc_url=None if settings.ENVIRONMENT == "production" else "/redoc",
    openapi_url=None if settings.ENVIRONMENT == "production" else "/openapi.json",
)

# =============================================================================
# slowapi rate limiting
# Must be registered before other middleware so rate-limit rejections still
# get the security headers added by SecurityHeadersMiddleware.
# =============================================================================

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
app.add_middleware(SlowAPIMiddleware)

# =============================================================================
# Middleware  (registered in reverse execution order — last added runs first)
# Execution order (outermost → innermost):
#   CORS → SecurityHeaders → InputSanitizer → RequestID → route handler
# =============================================================================

# CORS — must be outermost so preflight OPTIONS requests are handled before
# any authentication or business logic middleware touches the request.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Request-ID", "X-API-Key"],
    expose_headers=["X-Request-ID"],
    max_age=600,
)

# Security headers — applied to every response after the route handler returns.
# Registered after CORS so headers are present on OPTIONS responses too.
app.add_middleware(SecurityHeadersMiddleware)

# Input sanitization — rejects SQL injection patterns and invalid port
# identifiers before they reach any route handler or database call.
app.add_middleware(InputSanitizerMiddleware)


class RequestIDMiddleware(BaseHTTPMiddleware):
    """Propagates or generates an X-Request-ID header on every request.

    The ID is bound into the structlog context so every log line emitted
    during request processing carries the same request_id key, making
    CloudWatch Logs Insights traces trivial to filter.
    """

    async def dispatch(self, request: Request, call_next: Any) -> Any:
        request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        request.state.request_id = request_id
        structlog.contextvars.bind_contextvars(request_id=request_id)
        try:
            response = await call_next(request)
        finally:
            structlog.contextvars.clear_contextvars()
        response.headers["X-Request-ID"] = request_id
        return response


app.add_middleware(RequestIDMiddleware)

# =============================================================================
# Prometheus metrics
# setup_metrics() wraps prometheus_fastapi_instrumentator with the custom
# PCS counters defined in app.metrics.  /metrics excluded from OpenAPI schema.
# =============================================================================

setup_metrics(app)

# =============================================================================
# Routers
# =============================================================================

app.include_router(auth.router,       prefix="/api/v1/auth",       tags=["auth"])
app.include_router(vessels.router,    prefix="/api/v1/vessels",    tags=["vessels"])
app.include_router(cargo.router,      prefix="/api/v1/cargo",      tags=["cargo"])
app.include_router(containers.router, prefix="/api/v1/containers", tags=["containers"])
app.include_router(customs.router,    prefix="/api/v1/customs",    tags=["customs"])

# =============================================================================
# Health endpoints
# /health       — liveness probe  (is the process alive?)
# /health/ready — readiness probe (are backing services reachable?)
# =============================================================================

@app.get("/health", tags=["health"], summary="Liveness probe")
async def health() -> dict[str, str]:
    return {"status": "ok", "environment": settings.ENVIRONMENT}


@app.get("/health/ready", tags=["health"], summary="Readiness probe")
async def health_ready(request: Request) -> JSONResponse:
    checks: dict[str, str] = {}
    overall = "ok"

    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception as exc:
        logger.warning("readiness_check_failed", check="database", error=str(exc))
        checks["database"] = "error"
        overall = "degraded"

    try:
        redis: aioredis.Redis | None = getattr(request.app.state, "redis", None)
        if redis is None:
            raise RuntimeError("not initialised")
        await redis.ping()
        checks["redis"] = "ok"
    except Exception as exc:
        logger.warning("readiness_check_failed", check="redis", error=str(exc))
        checks["redis"] = "error"
        overall = "degraded"

    try:
        producer = getattr(request.app.state, "kafka_producer", None)
        if producer is None:
            raise RuntimeError("not initialised")
        checks["kafka"] = "ok"
    except Exception as exc:
        logger.warning("readiness_check_failed", check="kafka", error=str(exc))
        checks["kafka"] = "error"
        overall = "degraded"

    http_status = (
        status.HTTP_200_OK
        if overall == "ok"
        else status.HTTP_503_SERVICE_UNAVAILABLE
    )
    return JSONResponse(
        status_code=http_status,
        content={"status": overall, "checks": checks},
    )


# =============================================================================
# Error handlers
# =============================================================================

@app.exception_handler(RequestValidationError)
async def validation_error_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    logger.warning(
        "validation_error",
        path=request.url.path,
        errors=exc.errors(),
    )
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={
            "error": "validation_error",
            "message": "Request payload did not pass validation.",
            "details": exc.errors(),
            "request_id": getattr(request.state, "request_id", None),
        },
    )


@app.exception_handler(Exception)
async def unhandled_error_handler(
    request: Request, exc: Exception
) -> JSONResponse:
    logger.error(
        "unhandled_error",
        path=request.url.path,
        error_type=type(exc).__name__,
        detail=str(exc),
        exc_info=True,
    )
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "error": "internal_server_error",
            "message": "An unexpected error occurred. The incident has been logged.",
            "request_id": getattr(request.state, "request_id", None),
        },
    )
