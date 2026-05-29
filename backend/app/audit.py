"""Immutable audit logging for the PCS Port Community System.

All sensitive operations — vessel call mutations, customs submissions, user
management, and data access — are written to the ``pcs_audit`` database as
append-only ``audit_events`` rows.  Suspicious or malformed requests are
written to ``security_events``.

Immutability is enforced at two independent layers:
  1. PostgreSQL trigger (see infrastructure/rds/audit_schema.sql) raises an
     exception on any UPDATE or DELETE against either table.
  2. The pcs_audit_writer DB role has only INSERT privilege — the application
     connection cannot run UPDATE or DELETE even if the code tries to.

Audit reads (e.g. compliance reports) use a separate read-only role.

Usage:
    from app.audit import AuditAction, audit_log, log_security_event

    await audit_log(
        action=AuditAction.CREATE,
        resource_type="vessel_call",
        resource_id=str(vessel_call.id),
        new_value=vessel_call_dict,
        request=request,
        current_user=current_user,
    )
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime, timezone
from typing import Any

import structlog
from fastapi import Request
from sqlalchemy import String, Text, event, text
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.config import settings
from app.models.user import User

logger = structlog.get_logger(__name__)


# ── Audit action enum ─────────────────────────────────────────────────────────

class AuditAction(str, enum.Enum):
    CREATE         = "CREATE"
    UPDATE         = "UPDATE"
    DELETE         = "DELETE"
    VIEW_SENSITIVE = "VIEW_SENSITIVE"   # e.g. downloading a full manifest
    LOGIN          = "LOGIN"
    LOGOUT         = "LOGOUT"
    LOGIN_FAILED   = "LOGIN_FAILED"
    PASSWORD_CHANGE = "PASSWORD_CHANGE"
    API_KEY_ISSUED  = "API_KEY_ISSUED"
    CUSTOMS_SUBMIT  = "CUSTOMS_SUBMIT"
    CUSTOMS_CLEARED = "CUSTOMS_CLEARED"
    HOLD_APPLIED    = "HOLD_APPLIED"


# ── Separate ORM base for pcs_audit ──────────────────────────────────────────

class AuditBase(DeclarativeBase):
    pass


# ── ORM models ────────────────────────────────────────────────────────────────

class AuditEvent(AuditBase):
    """Immutable business-operation audit record.

    Every field that could change (old/new value, timestamp) is set once at
    INSERT time.  The PostgreSQL trigger and INSERT-only DB role prevent
    any subsequent modification.
    """

    __tablename__ = "audit_events"

    id:             Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    # None for anonymous/system operations (e.g. ZATCA webhook)
    user_id:        Mapped[uuid.UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True, index=True)
    stakeholder_id: Mapped[uuid.UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True, index=True)
    action:         Mapped[str] = mapped_column(String(50), nullable=False)
    resource_type:  Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    resource_id:    Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    # JSON text — stored as TEXT so no JSON parsing on read in the audit DB
    old_value:      Mapped[str | None] = mapped_column(Text, nullable=True)
    new_value:      Mapped[str | None] = mapped_column(Text, nullable=True)
    ip_address:     Mapped[str] = mapped_column(String(45), nullable=False)   # IPv4/IPv6
    user_agent:     Mapped[str] = mapped_column(String(500), nullable=False)
    # Immutable: always UTC, set at INSERT, never changed
    timestamp:      Mapped[datetime] = mapped_column(nullable=False)


class SecurityEvent(AuditBase):
    """Immutable record of rejected / suspicious requests."""

    __tablename__ = "security_events"

    id:         Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    event_type: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    ip_address: Mapped[str] = mapped_column(String(45), nullable=False, index=True)
    user_agent: Mapped[str] = mapped_column(String(500), nullable=False)
    path:       Mapped[str] = mapped_column(String(500), nullable=False)
    query:      Mapped[str] = mapped_column(String(2000), nullable=False)
    # Plain-text description of what was detected
    detail:     Mapped[str] = mapped_column(Text, nullable=False)
    timestamp:  Mapped[datetime] = mapped_column(nullable=False, index=True)


# ── ORM-level immutability guard ──────────────────────────────────────────────
# Prevents accidental ORM-level mutations even if the DB trigger is removed.

@event.listens_for(AuditEvent, "before_update")
@event.listens_for(SecurityEvent, "before_update")
def _block_audit_update(mapper: Any, connection: Any, target: Any) -> None:
    raise RuntimeError(
        f"Attempted UPDATE on immutable audit table '{target.__tablename__}'. "
        "Audit records are append-only."
    )


@event.listens_for(AuditEvent, "before_delete")
@event.listens_for(SecurityEvent, "before_delete")
def _block_audit_delete(mapper: Any, connection: Any, target: Any) -> None:
    raise RuntimeError(
        f"Attempted DELETE on immutable audit table '{target.__tablename__}'. "
        "Audit records are append-only."
    )


# ── Database engine (separate from pcs_core) ─────────────────────────────────

def _build_audit_engine():
    return create_async_engine(
        settings.audit_database_url,
        pool_size=2,       # audit writes are low-volume
        max_overflow=3,
        pool_pre_ping=True,
        pool_recycle=3600,
    )


_audit_engine = _build_audit_engine()

_AuditSession = async_sessionmaker(
    _audit_engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autocommit=False,
    autoflush=False,
)


# ── Public helpers ────────────────────────────────────────────────────────────

def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _redact(value: Any, sensitive_keys: set[str] | None = None) -> str:
    """JSON-serialize value with sensitive fields redacted.

    Keys in sensitive_keys are replaced with '***' before serialisation
    so passwords, tokens, and credentials never reach the audit DB.
    """
    import json

    ALWAYS_REDACT = {
        "password", "hashed_password", "access_token", "refresh_token",
        "api_key", "secret_key", "zatca_client_secret", "webhook_secret",
        "token", "authorization",
    }
    redact_set = ALWAYS_REDACT | (sensitive_keys or set())

    def _walk(obj: Any) -> Any:
        if isinstance(obj, dict):
            return {
                k: "***" if k.lower() in redact_set else _walk(v)
                for k, v in obj.items()
            }
        if isinstance(obj, list):
            return [_walk(i) for i in obj]
        return obj

    return json.dumps(_walk(value), default=str)


async def audit_log(
    *,
    action: AuditAction,
    resource_type: str,
    resource_id: str,
    request: Request,
    current_user: User | None = None,
    old_value: dict[str, Any] | None = None,
    new_value: dict[str, Any] | None = None,
) -> None:
    """Write one immutable audit_events row.

    Failures are logged at WARNING level but never propagated — an audit
    write failure must not roll back the business transaction it decorates.
    """
    try:
        event_row = AuditEvent(
            id=uuid.uuid4(),
            user_id=current_user.id if current_user else None,
            stakeholder_id=current_user.stakeholder_id if current_user else None,
            action=action.value,
            resource_type=resource_type,
            resource_id=resource_id,
            old_value=_redact(old_value) if old_value is not None else None,
            new_value=_redact(new_value) if new_value is not None else None,
            ip_address=_client_ip(request),
            user_agent=request.headers.get("User-Agent", "")[:500],
            timestamp=datetime.now(timezone.utc),
        )
        async with _AuditSession() as session:
            session.add(event_row)
            await session.commit()
    except Exception as exc:
        logger.warning(
            "audit_log_write_failed",
            action=action.value,
            resource_type=resource_type,
            resource_id=resource_id,
            error=str(exc),
        )


async def log_security_event(
    *,
    event_type: str,
    ip_address: str,
    user_agent: str,
    path: str,
    query: str,
    detail: str,
) -> None:
    """Write one immutable security_events row.

    Called by InputSanitizerMiddleware and the auth lockout handler.
    Failures are swallowed — security logging must not degrade availability.
    """
    try:
        row = SecurityEvent(
            id=uuid.uuid4(),
            event_type=event_type,
            ip_address=ip_address,
            user_agent=user_agent[:500],
            path=path[:500],
            query=query[:2000],
            detail=detail[:2000],
            timestamp=datetime.now(timezone.utc),
        )
        async with _AuditSession() as session:
            session.add(row)
            await session.commit()
    except Exception as exc:
        logger.warning(
            "security_event_write_failed",
            event_type=event_type,
            ip_address=ip_address,
            error=str(exc),
        )
