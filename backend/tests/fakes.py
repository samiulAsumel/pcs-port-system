"""Stand-ins for the database session used by code that opens its own session."""
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, MagicMock


def result(one=None, many=()):
    r = MagicMock()
    r.scalar_one_or_none.return_value = one
    r.scalars.return_value.all.return_value = list(many)
    r.scalars.return_value.first.return_value = one
    return r


def session(*results):
    db = AsyncMock()
    db.add = MagicMock()
    if results:
        db.execute.side_effect = list(results)

    @asynccontextmanager
    async def begin():
        yield db

    db.begin = begin
    return db


def factory(db):
    @asynccontextmanager
    async def open_session():
        yield db

    return open_session
