"""Async Alembic environment for the AI-service vector store (reviewed §6.2).

The DSN comes from AI_DATABASE_URL via Settings, never from alembic.ini, so no
secret is committed. include_object restricts autogenerate and the metadata
comparison to the four AI-owned tables, so a shared dev database's Django tables
are never touched.
"""

from __future__ import annotations

import asyncio

from alembic import context
from sqlalchemy.ext.asyncio import create_async_engine

from src.infrastructure.config import get_settings
from src.modules.knowledge.store.models import Base

target_metadata = Base.metadata

_MANAGED_TABLES = frozenset(
    {
        "knowledge_chunk",
        "chunk_embedding",
        "embedding_token_day",
        "embedding_token_reservation",
    }
)


def include_object(obj, name, type_, reflected, compare_to):
    if type_ == "table":
        return name in _MANAGED_TABLES
    return True


def _database_url() -> str:
    settings = get_settings()
    if settings.ai_database_url is None:
        raise RuntimeError("AI_DATABASE_URL is required to run migrations.")
    return settings.ai_database_url.get_secret_value()


def do_run_migrations(connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        include_object=include_object,
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    engine = create_async_engine(_database_url(), poolclass=None)
    async with engine.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await engine.dispose()


def run_migrations_online() -> None:
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    raise RuntimeError("Offline migrations are not supported for the AI store.")
run_migrations_online()
