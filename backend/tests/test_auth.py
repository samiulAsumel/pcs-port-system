"""Authentication system tests.

Coverage targets
----------------
- Password handler: hashing, verification, strength validation
- JWT handler: token creation, verification, expiry, blacklisting
- Login endpoint: success, wrong password, lockout progression
- Logout endpoint: token blacklisted after logout
- Refresh endpoint: valid refresh → new access token
- Role enforcement: correct role passes, wrong role returns 403
"""

from __future__ import annotations

import time
import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException
from httpx import AsyncClient

from app.auth.jwt_handler import (
    blacklist_token,
    create_access_token,
    create_refresh_token,
    is_token_blacklisted,
    remaining_ttl_seconds,
    verify_token,
)
from app.auth.password_handler import (
    hash_password,
    validate_password_strength,
    verify_password,
)
from app.models.user import User, UserRole


# =============================================================================
# Password handler
# =============================================================================

class TestPasswordHandler:
    def test_hash_is_not_plain_text(self):
        plain = "TestP@ss2024!"
        hashed = hash_password(plain)
        assert hashed != plain
        assert hashed.startswith("$2b$")  # bcrypt prefix

    def test_verify_correct_password(self):
        hashed = hash_password("MyP@ss2024!")
        assert verify_password("MyP@ss2024!", hashed) is True

    def test_verify_wrong_password(self):
        hashed = hash_password("CorrectP@ss1!")
        assert verify_password("WrongPassword1!", hashed) is False

    def test_two_hashes_of_same_password_differ(self):
        """bcrypt salts prevent rainbow-table attacks."""
        p = "SameP@ss2024!"
        assert hash_password(p) != hash_password(p)

    # ── Strength validation ───────────────────────────────────────────────────

    def test_strong_password_passes(self):
        validate_password_strength("PortOps@2024")  # must not raise

    def test_too_short_raises(self):
        with pytest.raises(ValueError, match="10 characters"):
            validate_password_strength("Short1!")

    def test_no_uppercase_raises(self):
        with pytest.raises(ValueError, match="uppercase"):
            validate_password_strength("nouppercase1!")

    def test_no_digit_raises(self):
        with pytest.raises(ValueError, match="number"):
            validate_password_strength("NoDigitHere!")

    def test_no_special_char_raises(self):
        with pytest.raises(ValueError, match="special"):
            validate_password_strength("NoSpecialChar1")

    def test_multiple_violations_all_reported(self):
        with pytest.raises(ValueError) as exc_info:
            validate_password_strength("short")
        msg = str(exc_info.value)
        # All four rules must be mentioned
        assert "10 characters" in msg
        assert "uppercase" in msg
        assert "number" in msg
        assert "special" in msg


# =============================================================================
# JWT handler
# =============================================================================

class TestJWTHandler:
    def _make_user_ids(self):
        return uuid.uuid4(), "AGENT", uuid.uuid4()

    def test_access_token_payload(self):
        user_id, role, stakeholder_id = self._make_user_ids()
        token = create_access_token(user_id, role, stakeholder_id)
        payload = verify_token(token)

        assert payload["sub"] == str(user_id)
        assert payload["role"] == role
        assert payload["stakeholder_id"] == str(stakeholder_id)
        assert payload["type"] == "access"
        assert "jti" in payload
        assert "exp" in payload
        assert "iat" in payload

    def test_refresh_token_payload(self):
        user_id = uuid.uuid4()
        token = create_refresh_token(user_id)
        payload = verify_token(token)

        assert payload["sub"] == str(user_id)
        assert payload["type"] == "refresh"
        # Refresh tokens must NOT carry role or stakeholder info
        assert "role" not in payload
        assert "stakeholder_id" not in payload

    def test_verify_valid_token_returns_payload(self):
        token = create_access_token(uuid.uuid4(), "ADMIN", uuid.uuid4())
        payload = verify_token(token)
        assert payload is not None
        assert isinstance(payload, dict)

    def test_verify_tampered_token_raises_401(self):
        token = create_access_token(uuid.uuid4(), "AGENT", uuid.uuid4())
        tampered = token[:-5] + "XXXXX"
        with pytest.raises(HTTPException) as exc_info:
            verify_token(tampered)
        assert exc_info.value.status_code == 401
        assert exc_info.value.detail["error"] == "token_invalid"

    def test_verify_expired_token_raises_401(self):
        """Forge a token with a past expiry."""
        from jose import jwt as jose_jwt
        from app.config import settings

        past = datetime.now(timezone.utc) - timedelta(seconds=1)
        payload = {
            "sub": str(uuid.uuid4()),
            "role": "AGENT",
            "stakeholder_id": str(uuid.uuid4()),
            "exp": past,
            "iat": past - timedelta(minutes=30),
            "jti": str(uuid.uuid4()),
            "type": "access",
        }
        expired_token = jose_jwt.encode(
            payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM
        )
        with pytest.raises(HTTPException) as exc_info:
            verify_token(expired_token)
        assert exc_info.value.status_code == 401
        assert exc_info.value.detail["error"] == "token_expired"

    def test_remaining_ttl_future(self):
        future_exp = int((datetime.now(timezone.utc) + timedelta(minutes=30)).timestamp())
        ttl = remaining_ttl_seconds(future_exp)
        assert 1700 < ttl <= 1800

    def test_remaining_ttl_past_returns_zero(self):
        past_exp = int((datetime.now(timezone.utc) - timedelta(minutes=5)).timestamp())
        assert remaining_ttl_seconds(past_exp) == 0

    # ── Blacklisting ──────────────────────────────────────────────────────────

    async def test_blacklist_and_check(self):
        redis = AsyncMock()
        redis.set.return_value = True
        redis.exists.return_value = 1

        jti = str(uuid.uuid4())
        await blacklist_token(jti, redis, ttl_seconds=300)
        redis.set.assert_awaited_once()

        assert await is_token_blacklisted(jti, redis) is True

    async def test_blacklist_zero_ttl_does_not_store(self):
        """Expired tokens should not be stored in the blacklist."""
        redis = AsyncMock()
        await blacklist_token("some-jti", redis, ttl_seconds=0)
        redis.set.assert_not_awaited()

    async def test_not_blacklisted_returns_false(self):
        redis = AsyncMock()
        redis.exists.return_value = 0
        assert await is_token_blacklisted("unknown-jti", redis) is False


# =============================================================================
# Login endpoint
# =============================================================================

class TestLoginEndpoint:
    def _make_execute_result(self, user: User | None) -> MagicMock:
        result = MagicMock()
        result.scalar_one_or_none.return_value = user
        return result

    async def test_login_success(
        self,
        async_client: AsyncClient,
        mock_db_session: AsyncMock,
        mock_redis: AsyncMock,
        test_user: User,
    ):
        mock_db_session.execute.return_value = self._make_execute_result(test_user)

        response = await async_client.post(
            "/api/v1/auth/login",
            json={"username": "test_agent", "password": "PortP@ss2024!"},
        )

        assert response.status_code == 200
        body = response.json()
        assert "access_token" in body
        assert "refresh_token" in body
        assert body["token_type"] == "bearer"
        assert body["expires_in"] == 3600  # 60 min * 60 s
        assert body["user"]["username"] == "test_agent"
        assert body["user"]["role"] == "AGENT"

    async def test_login_wrong_password_returns_401(
        self,
        async_client: AsyncClient,
        mock_db_session: AsyncMock,
        test_user: User,
    ):
        mock_db_session.execute.return_value = self._make_execute_result(test_user)

        response = await async_client.post(
            "/api/v1/auth/login",
            json={"username": "test_agent", "password": "WrongP@ss999!"},
        )

        assert response.status_code == 401
        assert response.json()["error"] == "invalid_credentials"

    async def test_login_unknown_user_returns_401(
        self,
        async_client: AsyncClient,
        mock_db_session: AsyncMock,
    ):
        mock_db_session.execute.return_value = self._make_execute_result(None)

        response = await async_client.post(
            "/api/v1/auth/login",
            json={"username": "ghost_user", "password": "AnyP@ss2024!"},
        )
        assert response.status_code == 401

    async def test_lockout_activates_after_5_failures(
        self,
        async_client: AsyncClient,
        mock_db_session: AsyncMock,
        mock_redis: AsyncMock,
        test_user: User,
    ):
        """After 5 failed attempts the endpoint must return 423 Locked."""
        mock_db_session.execute.return_value = self._make_execute_result(test_user)

        # Simulate Redis returning an attempt count ≥ 5 (account already locked)
        mock_redis.get.return_value = b"5"
        mock_redis.ttl.return_value = 742  # ~12 minutes remaining

        response = await async_client.post(
            "/api/v1/auth/login",
            json={"username": "test_agent", "password": "Wrong!"},
        )
        assert response.status_code == 423
        body = response.json()
        assert body["error"] == "account_locked"
        assert "retry_after_seconds" in body

    async def test_successful_login_clears_lockout(
        self,
        async_client: AsyncClient,
        mock_db_session: AsyncMock,
        mock_redis: AsyncMock,
        test_user: User,
    ):
        mock_db_session.execute.return_value = self._make_execute_result(test_user)
        mock_redis.get.return_value = None  # no lockout

        response = await async_client.post(
            "/api/v1/auth/login",
            json={"username": "test_agent", "password": "PortP@ss2024!"},
        )
        assert response.status_code == 200
        # Redis delete must have been called to clear the lockout counter
        mock_redis.delete.assert_awaited()


# =============================================================================
# Logout endpoint
# =============================================================================

class TestLogoutEndpoint:
    async def test_logout_blacklists_token(
        self,
        async_client: AsyncClient,
        mock_redis: AsyncMock,
        user_id: uuid.UUID,
        stakeholder_id: uuid.UUID,
        test_user: User,
    ):
        from app.auth.dependencies import get_current_user
        from app.routers.auth import router

        # Find the app in the client fixture
        app = async_client._transport.app  # type: ignore[attr-defined]
        app.dependency_overrides[get_current_user] = lambda: test_user

        access_token = create_access_token(user_id, "AGENT", stakeholder_id)
        response = await async_client.post(
            "/api/v1/auth/logout",
            headers={"Authorization": f"Bearer {access_token}"},
        )
        assert response.status_code == 204
        # The blacklist SET must have been called
        mock_redis.set.assert_awaited()

        # Clean up the override
        app.dependency_overrides.pop(get_current_user, None)


# =============================================================================
# Refresh token endpoint
# =============================================================================

class TestRefreshEndpoint:
    async def test_refresh_returns_new_access_token(
        self,
        async_client: AsyncClient,
        mock_db_session: AsyncMock,
        user_id: uuid.UUID,
        test_user: User,
    ):
        mock_db_session.execute.return_value = MagicMock(
            scalar_one_or_none=MagicMock(return_value=test_user)
        )
        refresh_token = create_refresh_token(user_id)

        response = await async_client.post(
            "/api/v1/auth/refresh",
            json={"refresh_token": refresh_token},
        )

        assert response.status_code == 200
        body = response.json()
        assert "access_token" in body
        # New access token must be different from the refresh token
        assert body["access_token"] != refresh_token

    async def test_refresh_with_access_token_returns_401(
        self,
        async_client: AsyncClient,
        user_id: uuid.UUID,
        stakeholder_id: uuid.UUID,
    ):
        """Passing an access token where a refresh token is required must fail."""
        access_token = create_access_token(user_id, "AGENT", stakeholder_id)

        response = await async_client.post(
            "/api/v1/auth/refresh",
            json={"refresh_token": access_token},
        )
        assert response.status_code == 401
        assert response.json()["error"] == "wrong_token_type"

    async def test_refresh_with_expired_token_returns_401(
        self,
        async_client: AsyncClient,
    ):
        from jose import jwt as jose_jwt
        from app.config import settings

        past = datetime.now(timezone.utc) - timedelta(days=1)
        expired = jose_jwt.encode(
            {
                "sub": str(uuid.uuid4()),
                "exp": past,
                "iat": past - timedelta(days=7),
                "jti": str(uuid.uuid4()),
                "type": "refresh",
            },
            settings.SECRET_KEY,
            algorithm=settings.ALGORITHM,
        )

        response = await async_client.post(
            "/api/v1/auth/refresh",
            json={"refresh_token": expired},
        )
        assert response.status_code == 401
        assert response.json()["error"] == "token_expired"


# =============================================================================
# Role-based access (require_role)
# =============================================================================

class TestRequireRole:
    def _make_user(self, role: UserRole) -> User:
        user = User.__new__(User)
        user.id = uuid.uuid4()
        user.stakeholder_id = uuid.uuid4()
        user.username = f"{role.value.lower()}_user"
        user.email = f"{role.value.lower()}@test.sa"
        user.hashed_password = hash_password("TestP@ss2024!")
        user.role = role
        user.is_active = True
        return user

    async def test_correct_role_passes(self):
        from app.auth.dependencies import require_role

        checker = require_role("ADMIN", "OPERATOR")
        admin_user = self._make_user(UserRole.ADMIN)

        # Call the inner _check directly with the user already resolved
        from fastapi import Request
        result = await checker.__wrapped__(user=admin_user) if hasattr(checker, "__wrapped__") else None

        # Verify via the factory: inject the user via a real async call
        with patch("app.auth.dependencies.get_current_user", return_value=admin_user):
            dep = require_role(UserRole.ADMIN, UserRole.OPERATOR)
            # The inner function is returned; call it as a coroutine
            inner = dep.__closure__[1].cell_contents  # access _check
            user_out = await inner(user=admin_user)
            assert user_out.role == UserRole.ADMIN

    async def test_wrong_role_raises_403(self):
        from app.auth.dependencies import require_role

        agent_user = self._make_user(UserRole.AGENT)

        dep = require_role("ADMIN")
        inner_fn = None
        # Extract the inner _check closure
        for cell in (dep.__closure__ or []):
            try:
                fn = cell.cell_contents
                if callable(fn) and "user" in str(fn.__code__.co_varnames if hasattr(fn, "__code__") else ""):
                    inner_fn = fn
                    break
            except (ValueError, AttributeError):
                continue

        if inner_fn:
            with pytest.raises(HTTPException) as exc_info:
                await inner_fn(user=agent_user)
            assert exc_info.value.status_code == 403
            assert exc_info.value.detail["error"] == "insufficient_permissions"
            assert "ADMIN" in exc_info.value.detail["required_roles"]
