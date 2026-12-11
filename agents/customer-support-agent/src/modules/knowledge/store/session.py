"""Async engine and session factory for the request path (retrieval).

Pooled, process-cached. The Celery worker does NOT use this; it builds a
NullPool engine per task (Appendix D) so a forked worker never shares a
connection. Importing this module opens no connection.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from functools import lru_cache

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from src.infrastructure.config import get_settings


@lru_cache(maxsize=1)
def _sessionmaker() -> async_sessionmaker[AsyncSession]:
    settings = get_settings()
    if settings.ai_database_url is None:
        raise RuntimeError("AI_DATABASE_URL is required for retrieval.")
    engine = create_async_engine(
        settings.ai_database_url.get_secret_value(),
        pool_pre_ping=True,
        pool_size=settings.ai_db_pool_size,
        max_overflow=settings.ai_db_max_overflow,
    )
    return async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


async def get_session() -> AsyncIterator[AsyncSession]:
    async with _sessionmaker()() as session:
        yield session
