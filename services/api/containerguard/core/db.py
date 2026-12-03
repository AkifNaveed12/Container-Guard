"""Async SQLAlchemy engine, session lifecycle, and UUIDv7 generator."""

from __future__ import annotations

import os
import time
from collections.abc import AsyncIterator
from uuid import UUID

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Declarative base for all ContainerGuard ORM models."""


def uuid7() -> UUID:
    """Generate an RFC 9562 UUIDv7 using current UTC millisecond timestamp."""
    unix_ts_ms = int(time.time() * 1000) & ((1 << 48) - 1)
    rand_bytes = os.urandom(10)
    rand_a = int.from_bytes(rand_bytes[:2], "big") & 0x0FFF
    rand_b = int.from_bytes(rand_bytes[2:], "big") & ((1 << 62) - 1)

    value = (unix_ts_ms << 80) | (0x7 << 76) | (rand_a << 64) | (0b10 << 62) | rand_b
    return UUID(int=value)


class DatabaseManager:
    """Manages async SQLAlchemy engine and session factory."""

    def __init__(self, database_url: str) -> None:
        self.engine: AsyncEngine = create_async_engine(
            database_url,
            pool_pre_ping=True,
        )
        self.session_factory: async_sessionmaker[AsyncSession] = async_sessionmaker(
            self.engine,
            expire_on_commit=False,
        )

    async def close(self) -> None:
        """Dispose underlying database connection pool."""
        await self.engine.dispose()


_db_manager: DatabaseManager | None = None


def init_db(database_url: str) -> DatabaseManager:
    """Initialize global DatabaseManager for the process."""
    global _db_manager
    _db_manager = DatabaseManager(database_url)
    return _db_manager


def get_db_manager() -> DatabaseManager:
    """Return initialized DatabaseManager or raise RuntimeError."""
    if _db_manager is None:
        raise RuntimeError("DatabaseManager is not initialized")
    return _db_manager


async def get_db_session() -> AsyncIterator[AsyncSession]:
    """FastAPI dependency yielding an AsyncSession."""
    manager = get_db_manager()
    async with manager.session_factory() as session:
        yield session
