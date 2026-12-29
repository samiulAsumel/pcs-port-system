"""Who gets in: tokens, API keys, request rate, and what the health probe reports."""
import hashlib
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import jwt
import pytest
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from httpx import ASGITransport, AsyncClient

from app import main, rate_limiting
from app.auth import dependencies as auth
from app.config import settings
from app.dependencies import RateLimiter
from tests.fakes import factory, result, session

ID = uuid.uuid4()


def token(**claims):
    return HTTPAuthorizationCredentials(scheme="Bearer", credentials=jwt.encode(claims, settings.SECRET_KEY, algorithm=settings.ALGORITHM))


def store(**values):
    redis = AsyncMock()
    redis.get.side_effect = lambda key: next((v for k, v in values.items() if k in key), None)
    redis.exists.return_value = 0
    return redis


async def refused(call):
    with pytest.raises(HTTPException) as error:
        await call
    return error.value.status_code


async def current(credentials, redis, db):
    return await auth.get_current_user(credentials=credentials, redis=redis, db=db)


async def test_active_user_is_accepted():
    user = SimpleNamespace(id=ID, is_active=True)
    assert await current(token(sub=str(ID), type="access", jti="j"), store(), session(result(user))) is user


@pytest.mark.parametrize("claims", [{"sub": str(ID), "type": "refresh"}, {"type": "access"}, {"sub": "x", "type": "access"}])
async def test_wrong_kind_of_token_is_refused(claims):
    assert await refused(current(token(**claims), store(), session(result(None)))) == 401


@pytest.mark.parametrize("user", [None, SimpleNamespace(is_active=False)])
async def test_missing_or_disabled_user_is_refused(user):
    assert await refused(current(token(sub=str(ID), type="access"), store(), session(result(user)))) == 401


async def test_cached_disabled_flag_skips_the_database():
    db = session()
    assert await refused(current(token(sub=str(ID), type="access"), store(**{str(ID): b"0"}), db)) == 401
    db.execute.assert_not_awaited()


async def key_login(key, redis, db):
    return await auth.get_api_key(api_key=key, redis=redis, db=db)


async def test_api_key_is_looked_up_by_hash():
    owner = SimpleNamespace(id=ID)
    hashed = hashlib.sha256(b"key").hexdigest()
    assert await key_login("key", store(**{hashed: str(ID).encode()}), session(result(owner))) is owner


async def test_bad_api_keys_are_refused():
    hashed = hashlib.sha256(b"key").hexdigest()
    assert await refused(key_login(None, store(), session())) == 401
    assert await refused(key_login("key", store(), session())) == 401
    assert await refused(key_login("key", store(**{hashed: "not-a-uuid"}), session())) == 500
    assert await refused(key_login("key", store(**{hashed: str(ID)}), session(result(None)))) == 401


async def test_rate_limit_allows_then_blocks():
    redis, user = AsyncMock(), SimpleNamespace(id=ID)
    limiter = RateLimiter(max_requests=1)
    redis.incr.return_value = 1
    await limiter(MagicMock(), redis=redis, current_user=user)
    redis.expire.assert_awaited_once()
    redis.incr.return_value = 2
    assert await refused(limiter(MagicMock(), redis=redis, current_user=user)) == 429


@pytest.mark.parametrize(("header", "key"), [
    (token(stakeholder_id="s1").credentials, "stakeholder:s1"), ("garbage", "ip:1.2.3.4"), (token(sub="x").credentials, "ip:1.2.3.4")])
def test_limit_key_is_the_stakeholder_or_the_address(header, key):
    request = SimpleNamespace(headers={"Authorization": f"Bearer {header}"}, client=SimpleNamespace(host="1.2.3.4"))
    assert rate_limiting._key_by_stakeholder(request) == key


async def probe(path):
    async with AsyncClient(transport=ASGITransport(app=main.app, raise_app_exceptions=False), base_url="http://localhost") as client:
        return await client.get(path)


async def test_health_reports_ready_and_degraded(monkeypatch):
    engine = MagicMock()
    engine.connect = factory(AsyncMock())
    monkeypatch.setattr(main, "engine", engine)
    main.app.state.redis, main.app.state.kafka_producer = AsyncMock(), AsyncMock()
    assert (await probe("/health/ready")).status_code == 200
    main.app.state.redis, main.app.state.kafka_producer = None, None
    engine.connect = MagicMock(side_effect=OSError("down"))
    reply = await probe("/health/ready")
    assert reply.status_code == 503
    assert reply.json()["status"] == "degraded"


async def test_unexpected_error_hides_the_details():
    reply = await main.unhandled_error_handler(
        SimpleNamespace(url=SimpleNamespace(path="/x"), state=SimpleNamespace()), RuntimeError("secret detail"))
    assert reply.status_code == 500
    assert b"secret detail" not in reply.body
