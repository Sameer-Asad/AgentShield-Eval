"""Async SQLAlchemy engine & session maker (NullPool: safe across Celery's per-task event loops)."""
from __future__ import annotations

from contextlib import asynccontextmanager

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from src.db.models import Base
from src.utils.config import get_settings

_engine: AsyncEngine | None = None
_maker: async_sessionmaker[AsyncSession] | None = None
_url: str | None = None


def get_engine() -> AsyncEngine:
    global _engine, _maker, _url
    url = get_settings().database_url
    if not url:
        raise RuntimeError("DATABASE_URL is not set")
    if _engine is None or url != _url:
        _engine = create_async_engine(url, poolclass=NullPool)
        _maker = async_sessionmaker(_engine, expire_on_commit=False)
        _url = url
    return _engine


async def init_db() -> None:
    async with get_engine().begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


@asynccontextmanager
async def get_session():
    get_engine()
    assert _maker is not None
    async with _maker() as session:
        yield session


async def dispose() -> None:
    global _engine, _maker, _url
    if _engine is not None:
        await _engine.dispose()
    _engine = _maker = _url = None