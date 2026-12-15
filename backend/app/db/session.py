"""Async Database Engine and Session Factory."""

import logging
import os
import uuid
from typing import AsyncGenerator
from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

from app.core.config import get_settings

logger = logging.getLogger(__name__)

_engine: AsyncEngine | None = None
_sessionmaker: async_sessionmaker[AsyncSession] | None = None


def get_engine() -> AsyncEngine:
    global _engine
    if _engine is None:
        settings = get_settings()
        db_url = settings.DATABASE_URL
        if db_url.startswith("postgresql://"):
            db_url = db_url.replace("postgresql://", "postgresql+asyncpg://", 1)
        elif db_url.startswith("postgres://"):
            db_url = db_url.replace("postgres://", "postgresql+asyncpg://", 1)

        connect_args: dict = {"timeout": 10}
        if settings.DATABASE_SSL_MODE.lower() in ("require", "verify-ca", "verify-full"):
            connect_args["ssl"] = "require"
        # In Supabase transaction pooler (port 6543) / Supavisor / Vercel serverless,
        # disable asyncpg statement caches and use unique prepared statement names
        # to prevent DuplicatePreparedStatementError under pgbouncer transaction mode.
        if ":6543" in db_url or "pooler.supabase.com" in db_url or os.getenv("VERCEL"):
            connect_args["statement_cache_size"] = 0
            connect_args["prepared_statement_cache_size"] = 0
            connect_args["prepared_statement_name_func"] = lambda: f"__asyncpg_{uuid.uuid4()}__"

        if os.getenv("VERCEL"):
            _engine = create_async_engine(
                db_url,
                poolclass=NullPool,
                echo=False,
                connect_args=connect_args,
            )
        else:
            _engine = create_async_engine(
                db_url,
                pool_size=max(settings.DATABASE_POOL_SIZE, 20),
                max_overflow=max(settings.DATABASE_MAX_OVERFLOW, 20),
                pool_pre_ping=False,
                pool_recycle=120,
                pool_timeout=15,
                echo=False,
                connect_args=connect_args,
            )
    return _engine


def get_sessionmaker() -> async_sessionmaker[AsyncSession]:
    global _sessionmaker
    if _sessionmaker is None:
        engine = get_engine()
        _sessionmaker = async_sessionmaker(
            bind=engine,
            class_=AsyncSession,
            expire_on_commit=False,
            autoflush=False,
        )
    return _sessionmaker


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI request-scoped database session dependency."""
    session_factory = get_sessionmaker()
    async with session_factory() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


async def check_db_connection() -> bool:
    """Verifies live database connectivity via SELECT 1."""
    try:
        engine = get_engine()
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return True
    except Exception as e:
        logger.warning(f"Database health check failed: {e}")
        return False
