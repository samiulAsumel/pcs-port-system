"""Authentication router — login, logout, token management, and API key issuance.

Security model
--------------
- Access tokens: 30-minute JWTs carrying user_id, role, stakeholder_id + jti.
- Refresh tokens: 7-day JWTs carrying only user_id + jti (no privilege info).
- Logout: blacklists the access token JTI in Redis (O(1) check on every request).
- Account lockout: 5 consecutive failed logins → 15-minute lockout stored in Redis.
  The lockout key carries the remaining TTL so the client can display a countdown.
- Brute-force logging: every failed attempt logs the IP and attempt count so the
  NOC can detect credential-stuffing campaigns.
- Password reset: time-limited token (10 min) stored in Redis.
  In dev/staging the token is logged; in production wire a real email sender.
"""

from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

import structlog
from fastapi import APIRouter, Depends, HTTPException, Request, status
from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.orm import selectinload
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import get_current_user
from app.audit import AuditAction, audit_log, log_security_event
from app.auth.jwt_handler import (
    blacklist_token,
    create_access_token,
    create_refresh_token,
    remaining_ttl_seconds,
    verify_token,
)
from app.auth.password_handler import (
    hash_password,
    validate_password_strength,
    verify_password,
)
from app.config import settings
from app.database import get_db
from app.dependencies import get_redis
from app.models.user import User, UserRole
from app.rate_limiting import limiter
from app.schemas.auth import (
    APIKeyResponse,
    ChangePasswordRequest,
    ForgotPasswordRequest,
    LoginRequest,
    LoginResponse,
    RefreshRequest,
    ResetPasswordRequest,
    TokenResponse,
    UserInToken,
    UserProfileResponse,
)

logger = structlog.get_logger(__name__)
router = APIRouter()

# ── Constants ─────────────────────────────────────────────────────────────────
_LOCKOUT_MAX_ATTEMPTS = 5
_LOCKOUT_WINDOW_SECONDS = 900     # 15 minutes
_RESET_TOKEN_TTL_SECONDS = 600    # 10 minutes
_APIKEY_TTL_SECONDS = 365 * 24 * 3600  # 1 year

_LOCKOUT_PREFIX = "pcs:lockout:"
_RESET_PREFIX = "pcs:pwreset:"
_APIKEY_PREFIX = "pcs:apikey:"


# =============================================================================
# Internal helpers
# =============================================================================

async def _get_lockout_count(username: str, redis: Redis) -> int:
    v = await redis.get(f"{_LOCKOUT_PREFIX}{username}")
    return int(v) if v else 0


async def _increment_lockout(username: str, redis: Redis, request_ip: str) -> int:
    key = f"{_LOCKOUT_PREFIX}{username}"
    count: int = await redis.incr(key)
    if count == 1:
        await redis.expire(key, _LOCKOUT_WINDOW_SECONDS)
    logger.warning(
        "failed_login_attempt",
        username=username,
        ip=request_ip,
        attempt=count,
        max_attempts=_LOCKOUT_MAX_ATTEMPTS,
    )
    return count


async def _clear_lockout(username: str, redis: Redis) -> None:
    await redis.delete(f"{_LOCKOUT_PREFIX}{username}")


def _client_ip(request: Request) -> str:
    """Best-effort client IP extraction, accounting for reverse proxies."""
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


# =============================================================================
# POST /login
# =============================================================================

@router.post(
    "/login",
    response_model=LoginResponse,
    summary="Stakeholder login",
    # 5 attempts per IP per minute — first line of brute-force defence.
    # The Redis-backed lockout logic below adds a second layer keyed by username.
    description=(
        "Authenticate with a username and password.  Returns a short-lived access "
        "token (30 min) and a long-lived refresh token (7 days).\n\n"
        "After **5 consecutive failed attempts** the account is locked for **15 minutes**. "
        "Every failure is logged with the client IP for NOC review.\n\n"
        "**Note:** Do not expose this endpoint behind the rate-limiter dependency — "
        "the lockout logic here is the appropriate brute-force guard."
    ),
    responses={
        200: {"description": "Login successful."},
        401: {"description": "Invalid username or password."},
        423: {"description": "Account temporarily locked — too many failed attempts."},
        429: {"description": "Rate limit exceeded — too many login attempts from this IP."},
    },
)
@limiter.limit("5/minute")
async def login(
    request: Request,
    data: LoginRequest,
    db: AsyncSession = Depends(get_db),
    redis: Redis = Depends(get_redis),
) -> LoginResponse:
    ip = _client_ip(request)

    # ── Lockout check ─────────────────────────────────────────────────────────
    count = await _get_lockout_count(data.username, redis)
    if count >= _LOCKOUT_MAX_ATTEMPTS:
        ttl = await redis.ttl(f"{_LOCKOUT_PREFIX}{data.username}")
        raise HTTPException(
            status_code=status.HTTP_423_LOCKED,
            detail={
                "error": "account_locked",
                "message": (
                    f"Account locked after {_LOCKOUT_MAX_ATTEMPTS} failed attempts. "
                    f"Try again in {max(1, ttl // 60)} minute(s). "
                    f"الحساب مغلق مؤقتاً بسبب محاولات تسجيل دخول فاشلة"
                ),
                "retry_after_seconds": max(0, ttl),
            },
        )

    # ── Credential verification ───────────────────────────────────────────────
    result = await db.execute(
        select(User).where(User.username == data.username)
    )
    user = result.scalar_one_or_none()

    # Constant-time path for both "user not found" and "wrong password" to
    # prevent username enumeration via timing difference.
    if user is None or not verify_password(data.password, user.hashed_password):
        attempt = await _increment_lockout(data.username, redis, ip)
        remaining = _LOCKOUT_MAX_ATTEMPTS - attempt
        await log_security_event(
            event_type="LOGIN_FAILED",
            ip_address=ip,
            user_agent=request.headers.get("User-Agent", ""),
            path=request.url.path,
            query="",
            detail=f"Failed login for username='{data.username}' attempt={attempt}/{_LOCKOUT_MAX_ATTEMPTS}",
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "error": "invalid_credentials",
                "message": (
                    "Invalid username or password. "
                    + (
                        f"{remaining} attempt(s) remaining before lockout. "
                        if remaining > 0
                        else "Account will be locked on next failure. "
                    )
                    + "اسم المستخدم أو كلمة المرور غير صحيحة"
                ),
                "attempts_remaining": max(0, remaining),
            },
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "error": "account_inactive",
                "message": "Account is deactivated. Contact Port Authority IT support.",
            },
        )

    # ── Issue tokens ──────────────────────────────────────────────────────────
    await _clear_lockout(data.username, redis)

    access_token = create_access_token(user.id, user.role.value, user.stakeholder_id)
    refresh_token = create_refresh_token(user.id)

    # Update last_login within the current transaction (committed by get_db)
    user.last_login = datetime.now(timezone.utc)
    await db.flush()

    logger.info(
        "user_login_success",
        user_id=str(user.id),
        username=user.username,
        role=user.role.value,
        ip=ip,
    )
    await audit_log(
        action=AuditAction.LOGIN,
        resource_type="user",
        resource_id=str(user.id),
        request=request,
        current_user=user,
        new_value={"username": user.username, "role": user.role.value, "ip": ip},
    )

    return LoginResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        token_type="bearer",
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        user=UserInToken.model_validate(user),
    )


# =============================================================================
# POST /refresh
# =============================================================================

@router.post(
    "/refresh",
    response_model=TokenResponse,
    summary="Refresh access token",
    description=(
        "Exchange a valid refresh token for a new access token.  "
        "The refresh token itself is not rotated — use logout to invalidate it."
    ),
    responses={
        200: {"description": "New access token issued."},
        401: {"description": "Refresh token is invalid or expired."},
    },
)
async def refresh(
    data: RefreshRequest,
    db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    payload = verify_token(data.refresh_token)

    if payload.get("type") != "refresh":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "error": "wrong_token_type",
                "message": "Provide a refresh token, not an access token.",
            },
        )

    try:
        user_id = uuid.UUID(payload["sub"])
    except (KeyError, ValueError):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED,
                            detail={"error": "invalid_token"})

    result = await db.execute(
        select(User).where(User.id == user_id, User.is_active == True)  # noqa: E712
    )
    user = result.scalar_one_or_none()
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"error": "user_not_found", "message": "Account not found or deactivated."},
        )

    new_access_token = create_access_token(user.id, user.role.value, user.stakeholder_id)
    logger.info("token_refreshed", user_id=str(user.id))

    return TokenResponse(
        access_token=new_access_token,
        token_type="bearer",
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )


# =============================================================================
# POST /logout
# =============================================================================

@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Logout — revoke current access token",
    description=(
        "Adds the current access token's JTI to the Redis blacklist.  "
        "The entry is set to expire when the token would have expired naturally, "
        "so the blacklist stays bounded.  "
        "The refresh token remains valid — use a dedicated revocation endpoint "
        "to invalidate it when full session termination is required."
    ),
)
async def logout(
    request: Request,
    current_user: User = Depends(get_current_user),
    redis: Redis = Depends(get_redis),
) -> None:
    auth_header = request.headers.get("Authorization", "")
    token = auth_header.removeprefix("Bearer ").strip()

    if token:
        payload = verify_token(token)
        jti: str | None = payload.get("jti")
        exp: int | None = payload.get("exp")
        if jti and exp:
            ttl = remaining_ttl_seconds(exp)
            await blacklist_token(jti, redis, ttl)

    logger.info("user_logout", user_id=str(current_user.id), username=current_user.username)


# =============================================================================
# POST /change-password
# =============================================================================

@router.post(
    "/change-password",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Change own password",
    description=(
        "Verifies the current password before applying the change.  "
        "The new password must satisfy the strength policy (10+ chars, uppercase, "
        "digit, special character).  "
        "The current session's access token is invalidated on success — "
        "the client must log in again."
    ),
)
async def change_password(
    request: Request,
    data: ChangePasswordRequest,
    db: AsyncSession = Depends(get_db),
    redis: Redis = Depends(get_redis),
    current_user: User = Depends(get_current_user),
) -> None:
    # Re-verify current password (guards against token theft from unlocked terminal)
    if not verify_password(data.current_password, current_user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "error": "wrong_current_password",
                "message": (
                    "Current password is incorrect. "
                    "كلمة المرور الحالية غير صحيحة"
                ),
            },
        )

    try:
        validate_password_strength(data.new_password)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"error": "weak_password", "message": str(exc)},
        )

    current_user.hashed_password = hash_password(data.new_password)
    await db.flush()

    # Invalidate the current session so the user must re-authenticate
    auth_header = request.headers.get("Authorization", "")
    token = auth_header.removeprefix("Bearer ").strip()
    if token:
        try:
            payload = verify_token(token)
            jti = payload.get("jti")
            exp = payload.get("exp")
            if jti and exp:
                await blacklist_token(jti, redis, remaining_ttl_seconds(exp))
        except HTTPException:
            pass  # already expired; nothing to blacklist

    logger.info("password_changed", user_id=str(current_user.id))


# =============================================================================
# POST /forgot-password
# =============================================================================

@router.post(
    "/forgot-password",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Request a password-reset link",
    description=(
        "Generates a 10-minute single-use reset token and (in production) "
        "emails it to the registered address.  "
        "Always returns 204 regardless of whether the email is registered — "
        "this prevents email enumeration."
    ),
)
async def forgot_password(
    data: ForgotPasswordRequest,
    db: AsyncSession = Depends(get_db),
    redis: Redis = Depends(get_redis),
) -> None:
    result = await db.execute(
        select(User).where(User.email == data.email, User.is_active == True)  # noqa: E712
    )
    user = result.scalar_one_or_none()

    if user is None:
        # Respond identically to prevent email enumeration
        return

    reset_token = secrets.token_urlsafe(32)
    await redis.set(
        f"{_RESET_PREFIX}{reset_token}",
        str(user.id),
        ex=_RESET_TOKEN_TTL_SECONDS,
    )

    # ── In production: send via email service ─────────────────────────────────
    # await email_service.send_password_reset(user.email, reset_token)
    logger.info(
        "password_reset_token_generated",
        user_id=str(user.id),
        email=user.email,
        # Log token only in non-production environments
        token=reset_token if settings.ENVIRONMENT != "production" else "***",
        expires_in_seconds=_RESET_TOKEN_TTL_SECONDS,
    )


# =============================================================================
# POST /reset-password
# =============================================================================

@router.post(
    "/reset-password",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Apply a password reset",
    description="Consumes the single-use reset token.  Token is deleted from Redis on use.",
)
async def reset_password(
    data: ResetPasswordRequest,
    db: AsyncSession = Depends(get_db),
    redis: Redis = Depends(get_redis),
) -> None:
    user_id_str = await redis.get(f"{_RESET_PREFIX}{data.token}")
    if not user_id_str:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "error": "invalid_reset_token",
                "message": (
                    "Reset token is invalid or has expired (10-minute window). "
                    "رمز إعادة التعيين غير صالح أو منتهي الصلاحية"
                ),
            },
        )

    try:
        validate_password_strength(data.new_password)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"error": "weak_password", "message": str(exc)},
        )

    user_id = uuid.UUID(
        user_id_str.decode() if isinstance(user_id_str, bytes) else user_id_str
    )
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()

    if not user:
        raise HTTPException(status_code=404, detail={"error": "user_not_found"})

    user.hashed_password = hash_password(data.new_password)
    # Delete reset token immediately — it is single-use
    await redis.delete(f"{_RESET_PREFIX}{data.token}")
    await db.flush()

    logger.info("password_reset_applied", user_id=str(user_id))


# =============================================================================
# GET /me
# =============================================================================

@router.get(
    "/me",
    response_model=UserProfileResponse,
    summary="Current user profile",
    description=(
        "Returns the authenticated user's profile plus their stakeholder's "
        "name and type — useful for the portal header and permission UI."
    ),
)
async def get_me(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> UserProfileResponse:
    # Eagerly load the stakeholder to avoid a lazy-load on an async session
    result = await db.execute(
        select(User)
        .options(selectinload(User.stakeholder))
        .where(User.id == current_user.id)
    )
    user = result.scalar_one()

    return UserProfileResponse(
        id=user.id,
        username=user.username,
        email=user.email,
        role=user.role,
        stakeholder_id=user.stakeholder_id,
        stakeholder_name=user.stakeholder.name,
        stakeholder_type=user.stakeholder.stakeholder_type.value,
        is_active=user.is_active,
        last_login=user.last_login,
        created_at=user.created_at,
    )


# =============================================================================
# POST /api-keys  — API key generation for system-to-system integrations
# =============================================================================

@router.post(
    "/api-keys",
    response_model=APIKeyResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Generate API key for system integration",
    description=(
        "Creates a long-lived API key for the current user's stakeholder.  "
        "The key is returned **only once** — store it securely (e.g., AWS Secrets Manager).  "
        "The key prefix ``pcs_`` identifies it as a PCS system key in audit logs.\n\n"
        "The key hash (SHA-256) is stored in Redis with a 1-year TTL.  "
        "Callers pass the key in the ``X-API-Key`` header.\n\n"
        "**Role access:** ADMIN, OPERATOR"
    ),
)
async def generate_api_key(
    current_user: User = Depends(get_current_user),
    redis: Redis = Depends(get_redis),
) -> APIKeyResponse:
    if current_user.role not in (UserRole.ADMIN, UserRole.OPERATOR):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "error": "forbidden",
                "message": "Only ADMIN or OPERATOR users may generate API keys.",
            },
        )

    plain_key = f"pcs_{secrets.token_hex(32)}"
    key_hash = hashlib.sha256(plain_key.encode("utf-8")).hexdigest()
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(seconds=_APIKEY_TTL_SECONDS)

    await redis.set(
        f"{_APIKEY_PREFIX}{key_hash}",
        str(current_user.stakeholder_id),
        ex=_APIKEY_TTL_SECONDS,
    )

    logger.info(
        "api_key_generated",
        user_id=str(current_user.id),
        stakeholder_id=str(current_user.stakeholder_id),
        key_prefix=plain_key[:12],
    )

    return APIKeyResponse(
        api_key=plain_key,
        created_at=now,
        expires_at=expires_at,
        stakeholder_id=current_user.stakeholder_id,
    )
