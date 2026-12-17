"""Shared fixtures: a Postgres test database and signed-in clients. All data is synthetic.

One session-scoped engine; each test runs inside a transaction that is rolled back afterwards.
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator

import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

TEST_DB_URL = os.environ.get(
    "HEALTH_TEST_DATABASE_URL",
    "postgresql+asyncpg://postgres:postgres@localhost:5433/health_test",
)

# Before any app module reads its settings.
os.environ["HEALTH_DATABASE_URL"] = TEST_DB_URL
os.environ.setdefault("HEALTH_JWT_SECRET", "test-secret-key-do-not-use-in-prod")
os.environ["HEALTH_OWNER_EMAILS"] = "owner@example.com, Second.Owner@example.com"
os.environ["HEALTH_COOKIE_SECURE"] = "false"
os.environ["HEALTH_ENV"] = "test"
os.environ["HEALTH_PUBLIC_URL"] = "https://health.example.com"

from app import models  # noqa: F401
from app.db.base import Base

OWNER = "owner@example.com"


@pytest_asyncio.fixture(scope="session", loop_scope="session")
async def engine():
    eng = create_async_engine(TEST_DB_URL, poolclass=NullPool)
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    yield eng
    await eng.dispose()


@pytest_asyncio.fixture(loop_scope="session")
async def db(engine) -> AsyncIterator[AsyncSession]:
    connection = await engine.connect()
    transaction = await connection.begin()
    session = async_sessionmaker(
        bind=connection,
        expire_on_commit=False,
        class_=AsyncSession,
        join_transaction_mode="create_savepoint",
    )()
    try:
        yield session
    finally:
        await session.close()
        if transaction.is_active:
            await transaction.rollback()
        await connection.close()


@pytest_asyncio.fixture(loop_scope="session")
async def client_for(db):
    """client_for(email) -> an httpx client signed in as that user (None: signed out)."""
    from httpx import ASGITransport, AsyncClient
    from sqlalchemy import select

    from app.core.security import create_session_token
    from app.db.session import get_db
    from app.main import app
    from app.models import User

    async def _get_db():
        yield db
        await db.flush()

    app.dependency_overrides[get_db] = _get_db
    clients = []

    async def _make(email: str | None):
        client = AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
        if email is not None:
            user = await db.scalar(select(User).where(User.email == email.lower()))
            if user is None:
                user = User(email=email.lower(), name=email.split("@")[0])
                db.add(user)
                await db.flush()
            client.cookies.set("session", create_session_token(user.id, user.session_version or 0))
        clients.append(client)
        return client

    yield _make
    for c in clients:
        await c.aclose()
    app.dependency_overrides.clear()


@pytest_asyncio.fixture(loop_scope="session")
async def seeded(db, tmp_path_factory):
    """A synthetic raw tree (90 days) imported for OWNER. Returns (owner, stats, today)."""
    from datetime import date, timedelta

    from app.importer import ImportOptions, run_import
    from app.seed import DEMO_PERSON_ENTITY, generate_raw

    today = date(2026, 6, 30)
    root = tmp_path_factory.mktemp("raw")
    generate_raw(root, today - timedelta(days=89), 90, seed=3)
    run, stats = await run_import(db, ImportOptions(raw=root, owner_email=OWNER, ha_person=DEMO_PERSON_ENTITY), today)
    from app.importer import owner_user

    owner = await owner_user(db, OWNER)
    return owner, stats, today, root
