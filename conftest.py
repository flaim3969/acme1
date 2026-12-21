"""Shared pytest fixtures.

Tests run against an in-memory SQLite database (via ``aiosqlite``) so no PostgreSQL
server is needed. Every test gets a fresh, empty database.
"""
import os

# Must be set before ``auth`` is imported: a low bcrypt cost keeps the tests fast.
os.environ["BCRYPT_ROUNDS"] = "4"

import pytest_asyncio  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

import models  # noqa: E402,F401  (registers the tables on Base.metadata)
from db import Base, get_db  # noqa: E402
from main import app  # noqa: E402


@pytest_asyncio.fixture
async def client():
    """An HTTP client wired to the app with a throw-away in-memory database."""
    # StaticPool makes every connection share the same in-memory SQLite database.
    engine = create_async_engine(
        "sqlite+aiosqlite://",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async def override_get_db():
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http:
        yield http
    app.dependency_overrides.clear()
    await engine.dispose()


async def register_and_login(client, email: str, password: str = "password123") -> dict:
    """Create an account, log in, and return the ``Authorization`` header for it."""
    await client.post(
        "/auth/register", json={"email": email, "full_name": "Test User", "password": password}
    )
    response = await client.post("/auth/login", data={"username": email, "password": password})
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest_asyncio.fixture
async def alice(client):
    """Auth headers for the user ``alice@acme.com`` (usually the event creator)."""
    return await register_and_login(client, "alice@acme.com")


@pytest_asyncio.fixture
async def bob(client):
    """Auth headers for the user ``bob@acme.com``."""
    return await register_and_login(client, "bob@acme.com")


@pytest_asyncio.fixture
async def carol(client):
    """Auth headers for the user ``carol@acme.com``."""
    return await register_and_login(client, "carol@acme.com")


EVENT = {
    "title": "Product Launch",
    "description": "Launching version 2",
    "event_date": "2099-01-01T10:00:00Z",
    "location": "Main Hall",
    "max_capacity": 2,
}


async def create_event(client, headers: dict, **overrides) -> dict:
    """Create an event through the API (``EVENT`` merged with ``overrides``)."""
    response = await client.post("/events", json={**EVENT, **overrides}, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


@pytest_asyncio.fixture
async def event(client, alice):
    """A ready-made event with capacity 2, created by alice."""
    return await create_event(client, alice)
