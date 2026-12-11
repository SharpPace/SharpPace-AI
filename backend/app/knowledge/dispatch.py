"""Celery dispatch to the AI ingestion queue (Option 1, owner-confirmed).

Django does not import the AI task; it sends by name to the shared broker. The
message carries ids and version keys only — no content, no secrets (§5.3).
"""

from __future__ import annotations

from typing import Protocol

from django.conf import settings

from app_settings.celery import celery_app

INGEST_QUEUE = "knowledge_ingestion"
CRAWL_TASK = "knowledge.crawl_and_extract"


class IngestionDispatcher(Protocol):
    def dispatch(self, message: dict) -> None: ...


class CeleryDispatcher:
    def dispatch(self, message: dict) -> None:
        celery_app.send_task(CRAWL_TASK, args=[message], queue=INGEST_QUEUE)


class NullDispatcher:
    """Used in tests that assert enqueue via a spy, and in environments where
    ingestion is disabled."""

    def __init__(self) -> None:
        self.sent: list[dict] = []

    def dispatch(self, message: dict) -> None:
        self.sent.append(message)


def get_dispatcher() -> IngestionDispatcher:
    from django.utils.module_loading import import_string  # noqa: PLC0415

    return import_string(settings.KNOWLEDGE_INGESTION_DISPATCHER)()
