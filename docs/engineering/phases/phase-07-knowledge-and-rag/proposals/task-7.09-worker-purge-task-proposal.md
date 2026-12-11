# Task 7.09 — Corrected `worker.py` (register `knowledge.purge`) — Proposal

Status: **APPROVED by project owner (2026-12-10). Owner to incorporate the full file below into `ai/src/modules/knowledge/ingestion/worker.py`.** The assistant does not edit this file directly (CLAUDE.md §4).

Scope: one file, `ai/src/modules/knowledge/ingestion/worker.py`. It adds the `knowledge.purge` Celery task from task-7.09-purge-proposal.md §8.7. It is the only change needed to make `ai/tests/unit/test_purge_consumer.py::test_purge_task_is_registered_on_the_ingest_queue` pass. No other file changes. No migration.

Current state: the file has the two ingestion tasks only. `purge.py`, `budget.py`, `django_client.py` and `repository.py` are already incorporated.

Source check (CLAUDE.md §8a): the task follows the pattern the existing tasks in this file already use (`bind=True`, `max_retries=MAX_RETRIES`, `_backoff_seconds`, error-code-only logging). Context7 Celery `task_routes` glob matching (already verified for the purge proposal) routes `knowledge.purge` to `knowledge_ingestion` through the existing `knowledge.*` rule. No new dependency.

Changes from the current file:
1. Adds `from src.modules.knowledge.ingestion import purge as purge_mod` to the imports.
2. Updates the module docstring to list `knowledge.purge` on the same queue.
3. Adds the `purge` task at the end of the file.

Verification after incorporation: `cd ai && python -m pytest tests/unit/test_purge_consumer.py -q`, then `scripts/run-ai-tests.ps1 --cov=src -q`. Report the actual counts.

---

## Full file: `ai/src/modules/knowledge/ingestion/worker.py`

```python
"""Celery application and ingestion tasks for the knowledge queue (Option 1).

Flow: knowledge.crawl_and_extract -> knowledge.chunk_and_embed, both on the
`knowledge_ingestion` queue. knowledge.purge runs on the same queue (Task 7.09).

- Transient failures retry with exponential backoff and full jitter, up to
  MAX_RETRIES. After the last retry the job is reported failed.
- Terminal failures and unexpected errors are reported failed and not retried.
- A malformed message has no trusted job id, so it is logged and dropped; the
  outbox sweeper fails the job on timeout.

Each stage runs in one asyncio.run with a NullPool engine disposed in finally.
Only the Celery worker process imports this module; the FastAPI app must not,
because building the app reads required AI_CELERY_BROKER_URL.
"""

from __future__ import annotations

import asyncio
import logging
import random
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from celery import Celery
from celery.exceptions import SoftTimeLimitExceeded
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.pool import NullPool

from src.infrastructure.config import get_settings
from src.modules.knowledge.ingestion import purge as purge_mod
from src.modules.knowledge.ingestion import stages
from src.modules.knowledge.ingestion.errors import (
    IngestionError,
    TerminalIngestionError,
    TransientIngestionError,
    failure_code,
)
from src.modules.knowledge.ingestion.messages import IngestionJobMessage, parse_message

logger = logging.getLogger(__name__)

QUEUE_NAME = "knowledge_ingestion"
MAX_RETRIES = 3
BACKOFF_BASE_SECONDS = 5
BACKOFF_MAX_SECONDS = 300

CRAWL_SOFT_LIMIT_SECONDS = 150
CRAWL_HARD_LIMIT_SECONDS = 180
CHUNK_SOFT_LIMIT_SECONDS = 600
CHUNK_HARD_LIMIT_SECONDS = 660


def _build_celery_app() -> Celery:
    settings = get_settings()
    if settings.celery_broker_url is None:
        raise RuntimeError("AI_CELERY_BROKER_URL is required to run the knowledge worker.")
    app = Celery("sharppace_ai", broker=settings.celery_broker_url.get_secret_value())
    app.conf.update(
        task_acks_late=True,
        task_reject_on_worker_lost=True,
        worker_prefetch_multiplier=1,
        worker_max_tasks_per_child=50,
        task_default_queue=QUEUE_NAME,
        task_routes={"knowledge.*": {"queue": QUEUE_NAME}},
        task_serializer="json",
        accept_content=["json"],
        result_serializer="json",
        task_ignore_result=True,
        timezone="UTC",
        enable_utc=True,
    )
    return app


celery_app = _build_celery_app()


@asynccontextmanager
async def _engine_scope() -> AsyncIterator[AsyncEngine]:
    settings = get_settings()
    if settings.ai_database_url is None:
        raise RuntimeError("AI_DATABASE_URL is required to run the knowledge worker.")
    engine = create_async_engine(
        settings.ai_database_url.get_secret_value(),
        poolclass=NullPool,
        pool_pre_ping=True,
    )
    try:
        yield engine
    finally:
        await engine.dispose()


_STAGE_RUNNERS = {
    "crawl_and_extract": stages.run_crawl_and_extract,
    "chunk_and_embed": stages.run_chunk_and_embed,
}


async def _run_stage(stage_name: str, message: IngestionJobMessage) -> None:
    runner = _STAGE_RUNNERS[stage_name]
    async with _engine_scope() as engine:
        await runner(message, engine=engine)


def _backoff_seconds(retries: int) -> float:
    """Exponential backoff with full jitter, capped at BACKOFF_MAX_SECONDS."""
    ceiling = min(BACKOFF_MAX_SECONDS, BACKOFF_BASE_SECONDS * (2**retries))
    return random.uniform(0, ceiling)


def _record_failure(message: IngestionJobMessage, code: str) -> None:
    """Report a failed job to Django. If the report itself fails, log the code only;
    the outbox sweeper marks the job failed on timeout."""
    try:
        asyncio.run(stages.report_failure(message, error_code=code))
    except Exception:
        logger.error(
            "knowledge.ingestion.failure_report_failed",
            extra={"error_code": code, "job_id": str(message.job_id)},
        )


def _run_task(task: Any, payload: dict, stage_name: str) -> IngestionJobMessage | None:
    """Run one stage. Returns the parsed message on success, None otherwise."""
    try:
        message = parse_message(payload)
    except TerminalIngestionError as exc:
        logger.error(
            "knowledge.ingestion.malformed_message",
            extra={"error_code": exc.error_code, "stage": stage_name},
        )
        return None

    try:
        asyncio.run(_run_stage(stage_name, message))
        return message
    except TransientIngestionError as exc:
        if task.request.retries < MAX_RETRIES:
            # Re-queues this same stage with a jittered countdown.
            raise task.retry(
                exc=exc, countdown=_backoff_seconds(task.request.retries)
            )
        _record_failure(message, "transient_exhausted")
        return None
    except SoftTimeLimitExceeded:
        _record_failure(message, "time_limit")
        return None
    except IngestionError as exc:
        _record_failure(message, failure_code(exc))
        return None
    except Exception as exc:
        # Not retried: a retry would repeat a programming error. Only the type is logged.
        logger.error(
            "knowledge.ingestion.unexpected_error",
            extra={"error_type": type(exc).__name__},
        )
        _record_failure(message, "unexpected")
        return None


def _enqueue_chunk_stage(message: IngestionJobMessage, payload: dict) -> None:
    try:
        chunk_and_embed.apply_async(args=[payload], queue=QUEUE_NAME)
    except Exception:
        _record_failure(message, "enqueue_failed")


@celery_app.task(
    name="knowledge.crawl_and_extract",
    bind=True,
    max_retries=MAX_RETRIES,
    soft_time_limit=CRAWL_SOFT_LIMIT_SECONDS,
    time_limit=CRAWL_HARD_LIMIT_SECONDS,
)
def crawl_and_extract(self, payload: dict) -> None:
    message = _run_task(self, payload, "crawl_and_extract")
    if message is not None:
        _enqueue_chunk_stage(message, payload)


@celery_app.task(
    name="knowledge.chunk_and_embed",
    bind=True,
    max_retries=MAX_RETRIES,
    soft_time_limit=CHUNK_SOFT_LIMIT_SECONDS,
    time_limit=CHUNK_HARD_LIMIT_SECONDS,
)
def chunk_and_embed(self, payload: dict) -> None:
    _run_task(self, payload, "chunk_and_embed")


@celery_app.task(name="knowledge.purge", bind=True, max_retries=MAX_RETRIES)
def purge(self, **message: Any) -> None:
    """Django sends the purge message as kwargs (schema_version, organisation_id,
    scope, target_id). Keyword-only so a malformed message cannot shift arguments.

    A transient failure retries with the same backoff as the ingestion stages. A
    refused message is logged with its error code and scope only, and nothing is
    deleted. An exhausted transient failure is logged; the nightly reconciler is
    the backstop for rows that survive.
    """
    try:
        purge_mod.run_purge(message)
    except TransientIngestionError as exc:
        if self.request.retries < MAX_RETRIES:
            raise self.retry(exc=exc, countdown=_backoff_seconds(self.request.retries))
        logger.error(
            "knowledge.purge.transient_exhausted",
            extra={"scope": message.get("scope")},
        )
    except TerminalIngestionError as exc:
        logger.error(
            "knowledge.purge.refused",
            extra={"error_code": exc.error_code, "scope": message.get("scope")},
        )
```

---

## Test mapping

| Requirement | Test | File | Expected |
|---|---|---|---|
| Purge task registered on the ingest queue | `test_purge_task_is_registered_on_the_ingest_queue` | `ai/tests/unit/test_purge_consumer.py` | Pass |
| Other purge consumer tests (already passing with `purge.py`) | 6 tests in the same file | same | Pass, unchanged |
| Existing worker tests unaffected | `ai/tests/unit/test_worker.py` (11) | same folder | Pass, unchanged |

Last measured AI suite result (before this change): 307 passed, 1 failed, 2 skipped. Expected after this change: 308 passed, 2 skipped. These are projections; report actual numbers after incorporation.

---

## Deviations from the approved plan

None. The task body matches task-7.09-purge-proposal.md §8.7 except for the docstring, which now also describes the retry and refusal behaviour.

AWAITING PROJECT-OWNER APPROVAL — DO NOT IMPLEMENT DIRECTLY IN IDE.
