"""Every business route must refuse a caller who sends no token or a bad one."""
import re
import uuid
from unittest.mock import AsyncMock

import pytest
from fastapi.routing import APIRoute
from httpx import ASGITransport, AsyncClient

from app.database import get_db
from app.dependencies import get_redis
from app.main import app

# Routes that are meant to work without a token. The ZATCA webhook is checked by HMAC signature.
PUBLIC = re.compile(r"^/(api/v1/auth/(login|refresh|forgot-password|reset-password)|api/v1/customs/webhook|health|ready|live|metrics|$)|/health|/docs|/openapi|/redoc")

ROUTES = sorted(
    (method, route.path)
    for route in app.routes
    if isinstance(route, APIRoute) and not PUBLIC.search(route.path)
    for method in route.methods
)


def test_there_are_protected_routes():
    assert len(ROUTES) > 5


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer not-a-token"}], ids=["none", "bad"])
@pytest.mark.parametrize(("method", "path"), ROUTES)
async def test_route_refuses_without_valid_token(method, path, headers, mock_db_session, mock_redis):
    app.dependency_overrides[get_db] = lambda: mock_db_session
    app.dependency_overrides[get_redis] = lambda: mock_redis
    app.state.redis, app.state.kafka_producer = mock_redis, AsyncMock()
    try:
        url = path.replace("{container_number}", "MSCU1234566")  # a bad number is rejected first
        url = re.sub(r"\{[^}]+\}", str(uuid.uuid4()), url)
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as client:
            response = await client.request(method, url, headers=headers, json={})
    finally:
        app.dependency_overrides.clear()
    assert response.status_code in (401, 403), f"{method} {path} answered {response.status_code}"
