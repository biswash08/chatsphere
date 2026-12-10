"""Fixtures for database integration tests.

A dedicated ``chatsphere_test`` database is created on demand and its schema is
built from the ORM metadata. Each test runs inside a transaction that is rolled
back afterwards, so tests never leak state into one another.
"""

from __future__ import annotations

import app.database.models  # noqa: F401  (register all models)
import asyncpg
import pytest_asyncio
from app.core.config import get_settings
from app.database.base import Base
from app.database.session import get_db
from app.main import app
from app.redis.client import close_redis, get_redis
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

TEST_DB_NAME = "chatsphere_test"


def _admin_dsn() -> str:
    settings = get_settings()
    return (
        f"postgresql://{settings.postgres_user}:{settings.postgres_password}"
        f"@{settings.postgres_host}:{settings.postgres_port}/postgres"
    )


def _test_dsn() -> str:
    settings = get_settings()
    return (
        f"postgresql+asyncpg://{settings.postgres_user}:{settings.postgres_password}"
        f"@{settings.postgres_host}:{settings.postgres_port}/{TEST_DB_NAME}"
    )


@pytest_asyncio.fixture(scope="session", loop_scope="session")
async def test_engine():
    connection = await asyncpg.connect(_admin_dsn())
    try:
        exists = await connection.fetchval(
            "SELECT 1 FROM pg_database WHERE datname = $1", TEST_DB_NAME
        )
        if not exists:
            await connection.execute(f'CREATE DATABASE "{TEST_DB_NAME}"')
    finally:
        await connection.close()

    engine = create_async_engine(_test_dsn(), poolclass=NullPool)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

    try:
        yield engine
    finally:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
        await engine.dispose()


@pytest_asyncio.fixture(loop_scope="session")
async def db_session(test_engine):
    async with test_engine.connect() as connection:
        transaction = await connection.begin()
        session = AsyncSession(bind=connection, expire_on_commit=False)
        try:
            yield session
        finally:
            await session.close()
            await transaction.rollback()


async def _reset_database(engine) -> None:
    table_names = ", ".join(f'"{table.name}"' for table in Base.metadata.sorted_tables)
    async with engine.begin() as conn:
        await conn.execute(text(f"TRUNCATE TABLE {table_names} CASCADE"))


async def _reset_redis() -> None:
    redis = get_redis()
    for pattern in ("ratelimit:*", "ws_ticket:*"):
        keys = await redis.keys(pattern)
        if keys:
            await redis.delete(*keys)


@pytest_asyncio.fixture(loop_scope="session")
async def api_client(test_engine):
    """HTTP client wired to the test database and a clean Redis namespace."""

    async def override_get_db():
        async with AsyncSession(test_engine, expire_on_commit=False) as session:
            try:
                yield session
            except Exception:
                await session.rollback()
                raise

    app.dependency_overrides[get_db] = override_get_db
    await _reset_database(test_engine)
    await _reset_redis()

    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            yield client
    finally:
        app.dependency_overrides.clear()
        await _reset_database(test_engine)
        await _reset_redis()
        await close_redis()
