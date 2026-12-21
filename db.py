"""Asynchronous database connection and configuration.

Uses the SQLAlchemy 2.0 async engine with the ``asyncpg`` driver for PostgreSQL.
The connection string is read from the ``DATABASE_URL`` environment variable.
"""
import os
from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+asyncpg://postgres:postgres@localhost:5432/event_db",
)

# pool_pre_ping transparently replaces connections that were dropped by the server.
engine = create_async_engine(DATABASE_URL, pool_pre_ping=True)

# expire_on_commit=False keeps loaded attributes readable after a commit. With async
# sessions, touching an expired attribute would trigger an implicit lazy load, which
# is not allowed outside of an awaited call.
SessionLocal = async_sessionmaker(engine, expire_on_commit=False)


class Base(DeclarativeBase):
    """Declarative base class shared by all ORM models."""


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency that yields one database session per request."""
    async with SessionLocal() as session:
        yield session


async def init_models() -> None:
    """Create all tables that do not exist yet (called once at application start-up)."""
    import models  # noqa: F401  (imported so the models register themselves on Base)

    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
