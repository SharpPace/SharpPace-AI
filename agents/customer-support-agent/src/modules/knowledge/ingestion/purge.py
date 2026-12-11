"""Purge of vector-store rows for a removed scope, and the nightly reconciler (Task
7.09).

Django enqueues `knowledge.purge` for three scopes: `source` (archived or removed
source), `document` (deleted document) and `organisation` (purged organisation).
`run_purge` validates the message, then deletes inside one transaction with
app.org_id set, so row-level security applies.

Fail closed: an invalid message is refused as terminal and deletes nothing. The
reconciler stops before any delete if Django cannot be reached.

RECONCILE_ALERT_THRESHOLD is a module constant pending owner decision 6 (§7).
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from src.infrastructure.config import get_settings
from src.modules.knowledge.ingestion.budget import delete_org_budget_rows
from src.modules.knowledge.ingestion.django_client import DjangoInternalClient
from src.modules.knowledge.ingestion.errors import TerminalIngestionError
from src.modules.knowledge.store.repository import ChunkRepository

logger = logging.getLogger(__name__)

SCHEMA_VERSION = 1
SCOPES = frozenset({"source", "document", "organisation"})
RECONCILE_ALERT_THRESHOLD = 100


@asynccontextmanager
async def _session_scope() -> AsyncIterator[AsyncSession]:
    """One NullPool engine per call, disposed on exit (as in worker._engine_scope)."""
    settings = get_settings()
    if settings.ai_database_url is None:
        raise RuntimeError("AI_DATABASE_URL is required to run the purge.")
    engine = create_async_engine(
        settings.ai_database_url.get_secret_value(),
        poolclass=NullPool,
        pool_pre_ping=True,
    )
    try:
        async with AsyncSession(engine, expire_on_commit=False) as session:
            yield session
    finally:
        await engine.dispose()


def _uuid_or_refuse(value: object) -> str:
    try:
        return str(uuid.UUID(str(value)))
    except (TypeError, ValueError) as exc:
        raise TerminalIngestionError("purge identifier is not a UUID") from exc


def _parse(message: dict) -> tuple[str, str, str | None]:
    if message.get("schema_version") != SCHEMA_VERSION:
        raise TerminalIngestionError("unsupported purge schema version")
    scope = message.get("scope")
    if scope not in SCOPES:
        raise TerminalIngestionError("unknown purge scope")
    organisation_id = _uuid_or_refuse(message.get("organisation_id"))
    if scope == "organisation":
        return scope, organisation_id, None
    return scope, organisation_id, _uuid_or_refuse(message.get("target_id"))


async def _purge(scope: str, organisation_id: str, target_id: str | None) -> None:
    async with _session_scope() as session, session.begin():
        repo = ChunkRepository(session)
        if scope == "source":
            await repo.delete_source_chunks(
                organisation_id=organisation_id, source_id=target_id
            )
        elif scope == "document":
            await repo.delete_document_chunks(
                organisation_id=organisation_id, document_id=target_id
            )
        else:
            await repo.delete_org_chunks(organisation_id=organisation_id)
            await delete_org_budget_rows(session, organisation_id=organisation_id)


def run_purge(message: dict) -> None:
    """Validate and carry out one purge. Transient errors propagate for retry."""
    scope, organisation_id, target_id = _parse(message)
    asyncio.run(_purge(scope, organisation_id, target_id))


async def fetch_active_sources(organisation_id: str) -> list[str]:
    async with DjangoInternalClient.from_settings() as client:
        return await client.get_active_source_ids(organisation_id)


async def _reconcile(organisation_id: str) -> int:
    active_source_ids = await fetch_active_sources(organisation_id)
    async with _session_scope() as session, session.begin():
        removed = await ChunkRepository(session).delete_orphaned_chunks(
            organisation_id=organisation_id,
            active_source_ids=active_source_ids,
        )
    if removed > RECONCILE_ALERT_THRESHOLD:
        logger.warning(
            "knowledge.reconciler.orphans_over_threshold",
            extra={
                "organisation_id": organisation_id,
                "removed": removed,
                "threshold": RECONCILE_ALERT_THRESHOLD,
            },
        )
    return removed


def reconcile_organisation(*, organisation_id: object) -> int:
    """Delete vector rows for sources Django no longer holds active. Returns the
    count."""
    return asyncio.run(_reconcile(_uuid_or_refuse(organisation_id)))
