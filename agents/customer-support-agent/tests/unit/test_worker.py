"""Task 7.01 — Celery worker retry and failure policy (Appendix D.3 / D.7).

Retry policy is decided by exception class, never by message text:
- Transient errors retry with jittered backoff up to MAX_RETRIES, then report
  `transient_exhausted`.
- Terminal, security, time-limit and unexpected errors report once, no retry.
- A malformed message has no trusted job id: it is dropped, nothing is reported
  (the Django outbox sweeper fails the job on timeout).
- The chunk stage is enqueued only after the crawl stage succeeds.

Importing the worker builds a Celery app, which reads AI_CELERY_BROKER_URL and
AI_INTERNAL_TOKEN; a module-scoped fixture sets them and imports lazily, so
collection never fails on a missing broker. No broker connection is made.
"""

from __future__ import annotations

import types
from uuid import uuid4

import pytest
from celery.exceptions import SoftTimeLimitExceeded

from src.modules.knowledge.ingestion.errors import (
    IngestionSecurityError,
    TerminalIngestionError,
    TransientIngestionError,
)


class _Retry(Exception):
    """Stands in for celery's Retry, raised by Task.retry()."""


class _FakeTask:
    def __init__(self, retries: int = 0) -> None:
        self.request = types.SimpleNamespace(retries=retries)
        self.retried: dict | None = None

    def retry(self, *, exc, countdown):
        self.retried = {"exc": exc, "countdown": countdown}
        return _Retry()


def _payload(source_type: str = "document", **over: object) -> dict:
    data: dict = {
        "schema_version": 1,
        "job_id": str(uuid4()),
        "organisation_id": str(uuid4()),
        "knowledge_base_id": str(uuid4()),
        "source_id": str(uuid4()),
        "source_type": source_type,
        "processing_version": 2,
        "embedding_model_key": "amazon.titan-embed-text-v2:0@1024",
        "correlation_id": str(uuid4()),
    }
    if source_type in ("document", "manual"):
        data["document_id"] = str(uuid4())
    data.update(over)
    return data


def _record_recorder(monkeypatch, worker_mod):
    recorded: list[tuple] = []
    monkeypatch.setattr(
        worker_mod,
        "_record_failure",
        lambda message, code: recorded.append((message, code)),
    )
    return recorded


@pytest.mark.unit
def test_malformed_message_is_not_retried(monkeypatch, worker_mod):
    """A bad payload is dropped: no stage runs, nothing is reported, no retry."""
    recorded = _record_recorder(monkeypatch, worker_mod)
    ran = {"n": 0}
    monkeypatch.setattr(
        worker_mod, "_run_stage", lambda *a, **k: ran.__setitem__("n", ran["n"] + 1)
    )
    task = _FakeTask()

    result = worker_mod._run_task(task, {"not": "valid"}, "crawl_and_extract")

    assert result is None
    assert ran["n"] == 0
    assert recorded == []
    assert task.retried is None


@pytest.mark.unit
def test_transient_error_retries_below_limit(monkeypatch, worker_mod):
    recorded = _record_recorder(monkeypatch, worker_mod)

    def boom(*a, **k):
        raise TransientIngestionError("django down")

    monkeypatch.setattr(worker_mod, "_run_stage", boom)
    task = _FakeTask(retries=0)

    with pytest.raises(_Retry):
        worker_mod._run_task(task, _payload(), "crawl_and_extract")

    assert task.retried is not None
    assert task.retried["countdown"] >= 0
    assert recorded == []  # not reported while retries remain


@pytest.mark.unit
def test_transient_retries_then_reports(monkeypatch, worker_mod):
    recorded = _record_recorder(monkeypatch, worker_mod)

    def boom(*a, **k):
        raise TransientIngestionError("django down")

    monkeypatch.setattr(worker_mod, "_run_stage", boom)
    task = _FakeTask(retries=worker_mod.MAX_RETRIES)

    result = worker_mod._run_task(task, _payload(), "crawl_and_extract")

    assert result is None
    assert task.retried is None
    assert len(recorded) == 1
    assert recorded[0][1] == "transient_exhausted"


@pytest.mark.unit
def test_terminal_error_reports_without_retry(monkeypatch, worker_mod):
    recorded = _record_recorder(monkeypatch, worker_mod)

    def boom(*a, **k):
        raise TerminalIngestionError("bad file")

    monkeypatch.setattr(worker_mod, "_run_stage", boom)
    task = _FakeTask()

    result = worker_mod._run_task(task, _payload(), "chunk_and_embed")

    assert result is None
    assert task.retried is None
    assert recorded[0][1] == "terminal"


@pytest.mark.unit
@pytest.mark.security
def test_security_error_reports_security_policy(monkeypatch, worker_mod):
    recorded = _record_recorder(monkeypatch, worker_mod)

    def boom(*a, **k):
        raise IngestionSecurityError("ssrf blocked")

    monkeypatch.setattr(worker_mod, "_run_stage", boom)

    worker_mod._run_task(_FakeTask(), _payload(), "crawl_and_extract")

    assert recorded[0][1] == "security_policy"


@pytest.mark.unit
def test_unexpected_error_reports_code_only(monkeypatch, worker_mod):
    """An unknown exception reports 'unexpected' and is not retried."""
    recorded = _record_recorder(monkeypatch, worker_mod)

    def boom(*a, **k):
        raise ValueError("secret detail that must not leak")

    monkeypatch.setattr(worker_mod, "_run_stage", boom)
    task = _FakeTask()

    result = worker_mod._run_task(task, _payload(), "crawl_and_extract")

    assert result is None
    assert task.retried is None
    assert recorded[0][1] == "unexpected"


@pytest.mark.unit
def test_soft_time_limit_reports_time_limit(monkeypatch, worker_mod):
    recorded = _record_recorder(monkeypatch, worker_mod)

    def boom(*a, **k):
        raise SoftTimeLimitExceeded()

    monkeypatch.setattr(worker_mod, "_run_stage", boom)

    worker_mod._run_task(_FakeTask(), _payload(), "crawl_and_extract")

    assert recorded[0][1] == "time_limit"


@pytest.mark.unit
def test_successful_stage_returns_message(monkeypatch, worker_mod):
    recorded = _record_recorder(monkeypatch, worker_mod)

    async def ok(*a, **k):
        return None

    monkeypatch.setattr(worker_mod, "_run_stage", ok)

    message = worker_mod._run_task(_FakeTask(), _payload(), "crawl_and_extract")

    assert message is not None
    assert message.source_type == "document"
    assert recorded == []


@pytest.mark.unit
def test_chunk_enqueued_only_after_crawl_success(monkeypatch, worker_mod):
    enqueued: list = []
    monkeypatch.setattr(
        worker_mod,
        "_enqueue_chunk_stage",
        lambda message, payload: enqueued.append(message),
    )

    sentinel = object()
    monkeypatch.setattr(worker_mod, "_run_task", lambda *a, **k: sentinel)
    worker_mod.crawl_and_extract.run(_payload())
    assert enqueued == [sentinel]

    enqueued.clear()
    monkeypatch.setattr(worker_mod, "_run_task", lambda *a, **k: None)
    worker_mod.crawl_and_extract.run(_payload())
    assert enqueued == []


@pytest.mark.unit
def test_enqueue_failure_is_reported(monkeypatch, worker_mod):
    recorded = _record_recorder(monkeypatch, worker_mod)

    class _Boom:
        def apply_async(self, *a, **k):
            raise RuntimeError("broker unavailable")

    monkeypatch.setattr(worker_mod, "chunk_and_embed", _Boom())
    message = worker_mod.parse_message(_payload())

    worker_mod._enqueue_chunk_stage(message, _payload())

    assert recorded[0][1] == "enqueue_failed"


@pytest.mark.unit
def test_backoff_is_bounded_and_non_negative(worker_mod):
    for retries in range(0, 7):
        ceiling = min(
            worker_mod.BACKOFF_MAX_SECONDS,
            worker_mod.BACKOFF_BASE_SECONDS * (2**retries),
        )
        for _ in range(50):
            value = worker_mod._backoff_seconds(retries)
            assert 0.0 <= value <= ceiling
