"""Pydantic v2 schemas for authentication request / response payloads."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.models.user import UserRole


# =============================================================================
# Request schemas
# =============================================================================

class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=50)
    password: str = Field(..., min_length=1)


class RefreshRequest(BaseModel):
    refresh_token: str = Field(..., description="The refresh token issued at login.")


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(..., min_length=1)
    new_password: str = Field(..., min_length=10)

    @field_validator("new_password")
    @classmethod
    def new_must_differ(cls, v: str, info) -> str:
        if "current_password" in (info.data or {}) and v == info.data["current_password"]:
            raise ValueError(
                "New password must differ from the current password. "
                "كلمة المرور الجديدة يجب أن تختلف عن الحالية"
            )
        return v


class ForgotPasswordRequest(BaseModel):
    email: EmailStr = Field(..., description="Email address registered for the account.")


class ResetPasswordRequest(BaseModel):
    token: str = Field(..., description="Time-limited reset token received via email.")
    new_password: str = Field(..., min_length=10)


# =============================================================================
# Response schemas
# =============================================================================

class UserInToken(BaseModel):
    """Minimal user representation embedded in the login response."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    username: str
    email: str
    role: UserRole
    stakeholder_id: uuid.UUID


class LoginResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int = Field(..., description="Access token TTL in seconds.")
    user: UserInToken


class TokenResponse(BaseModel):
    """Returned by the /refresh endpoint."""

    access_token: str
    token_type: str = "bearer"
    expires_in: int = Field(..., description="Access token TTL in seconds.")


class UserProfileResponse(BaseModel):
    """Full profile returned by GET /me."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    username: str
    email: str
    role: UserRole
    stakeholder_id: uuid.UUID
    stakeholder_name: str
    stakeholder_type: str
    is_active: bool
    last_login: Optional[datetime] = None
    created_at: datetime


class APIKeyResponse(BaseModel):
    """Returned only once when a new API key is generated.

    The plain key is never stored — only its SHA-256 hash is retained in Redis.
    Once this response is returned the key cannot be retrieved again.
    """

    api_key: str = Field(..., description="Store this securely — it will not be shown again.")
    created_at: datetime
    expires_at: datetime
    stakeholder_id: uuid.UUID
