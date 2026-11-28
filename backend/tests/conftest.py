"""Test setup. Requires a real PostgreSQL with pgvector (no database mocking).

Set MIRA_TEST_DATABASE_URL to override the default local test database. The database is
migrated with Alembic once per run, so the migration itself is under test too.
"""

import asyncio
import os
import subprocess
import sys
from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

TEST_DB = os.environ.get(
    "MIRA_TEST_DATABASE_URL", "postgresql+asyncpg://mira:mira@localhost:5432/mira_test"
)
os.environ.update(
    MIRA_ENVIRONMENT="test",
    MIRA_DATABASE_URL=TEST_DB,
    MIRA_JWT_SECRET="test-secret-" + "x" * 40,
    MIRA_SECRET_ENCRYPTION_KEY=Fernet.generate_key().decode(),
    MIRA_AUTH_RATE_LIMIT_PER_MINUTE="1000",
    MIRA_AUTO_DOWNLOAD="false",
    MIRA_LOCAL_LLM_URL="",
)

from app.core.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402

BACKEND = Path(__file__).resolve().parents[1]
TABLES = "users, audit_events"  # everything else cascades from users


@pytest.fixture(scope="session", autouse=True)
def migrated_db():
    env = {**os.environ, "MIRA_DATABASE_URL": TEST_DB}
    for args in (["downgrade", "base"], ["upgrade", "head"]):
        subprocess.run(
            [sys.executable, "-m", "alembic", *args],
            cwd=BACKEND,
            env=env,
            check=True,
            capture_output=True,
        )


async def _truncate() -> None:
    engine = create_async_engine(TEST_DB)
    async with engine.begin() as conn:
        await conn.execute(text(f"TRUNCATE {TABLES} CASCADE"))
    await engine.dispose()


@pytest.fixture(autouse=True)
def clean_db():
    asyncio.run(_truncate())
    yield


@pytest.fixture
def settings() -> Settings:
    return Settings()


@pytest.fixture
async def app(settings):
    application = create_app(settings)
    async with application.router.lifespan_context(application):
        yield application


@pytest.fixture
async def client(app):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


@pytest.fixture
async def db(app):
    async with app.state.sessionmaker() as session:
        yield session


REGISTER = {
    "username": "esh",
    "email": "esh@example.com",
    "password": "correct horse battery",
    "device": {"device_name": "Desk PC", "platform": "windows"},
}


@pytest.fixture
async def registered(client):
    r = await client.post("/api/v1/auth/register", json=REGISTER)
    assert r.status_code == 201, r.text
    return r.json()


def bearer(tokens: dict) -> dict:
    return {"Authorization": f"Bearer {tokens['access_token']}"}


@pytest.fixture
def fake(app):
    from tests.fakes import FakeFactory

    f = FakeFactory()
    app.state.providers = f
    app.state.orchestrator.factory = f
    return f


async def add_key(client, tokens, provider, key="test-key-0000"):
    r = await client.put(f"/api/v1/keys/{provider}", json={"api_key": key}, headers=bearer(tokens))
    assert r.status_code == 200, r.text
    return r.json()
