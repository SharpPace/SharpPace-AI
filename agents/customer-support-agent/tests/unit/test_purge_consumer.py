"""Task 7.09 — AI-side purge consumer and nightly reconciler (proposal §6.5, Appendix
L).

Django enqueues `knowledge.purge` onto `knowledge_ingestion` when a source is
archived, a knowledge base is archived, or an organisation is purged. The AI
worker must consume it and delete the vector rows for that scope. Nothing in the
AI service handles that message yet, so these tests are RED until the owner
incorporates `src/modules/knowledge/ingestion/purge.py` and the worker
registration.

Proposed names (the owner may rename at incorporation, and the tests would move
with them): the module `src.modules.knowledge.ingestion.purge` exposes
`run_purge(message)`, `reconcile_organisation(organisation_id)`,
`fetch_active_sources(organisation_id)`, and a `ChunkRepository` it uses. The
repository is faked here, so no database is touched.

Covered:
- the task is registered on the ingest queue;
- a source purge deletes only that source, in that organisation;
- an organisation purge deletes its chunks and its budget rows (proposal F.4);
- an unknown scope is refused as terminal and deletes nothing;
- a transient AI-side fault is raised as transient, so the worker retries;
- the reconciler deletes rows whose source is no longer active, and alerts when the
  number of deletions crosses the threshold.
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from uuid import uuid4

import pytest

from src.modules.knowledge.ingestion.errors import (
    TerminalIngestionError,
    TransientIngestionError,
)


class _FakeSession:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    def begin(self):
        session = self

        class _Begin:
            async def __aenter__(self):
                return session

            async def __aexit__(self, *exc):
                return False

        return _Begin()


class _RecordingRepo:
    """Records every delete so a test can see exactly what was removed."""

    calls: list = []
    fail_with: Exception | None = None

    def __init__(self, session):
        pass

    async def delete_source_chunks(self, *, organisation_id, source_id):
        self.calls.append(
            ("delete_source_chunks", str(organisation_id), str(source_id))
        )
        if self.fail_with is not None:
            raise self.fail_with
        return 1

    async def delete_org_chunks(self, *, organisation_id):
        self.calls.append(("delete_org_chunks", str(organisation_id)))
        return 1

    async def delete_orphaned_chunks(self, *, organisation_id, active_source_ids):
        self.calls.append(
            ("delete_orphaned_chunks", str(organisation_id), sorted(active_source_ids))
        )
        return 3


@asynccontextmanager
async def _fake_session_scope():
    yield _FakeSession()


@pytest.fixture
def purge(worker_mod, monkeypatch):
    """The purge module with the repository and DB session replaced by fakes."""
    from src.modules.knowledge.ingestion import purge as purge_mod

    _RecordingRepo.calls = []
    _RecordingRepo.fail_with = None
    monkeypatch.setattr(purge_mod, "_session_scope", _fake_session_scope)
    monkeypatch.setattr(purge_mod, "ChunkRepository", _RecordingRepo)
    return purge_mod


def _message(scope, target_id=None, organisation_id=None):
    return {
        "schema_version": 1,
        "organisation_id": str(organisation_id or uuid4()),
        "scope": scope,
        "target_id": str(target_id) if target_id else None,
    }


def test_purge_task_is_registered_on_the_ingest_queue(worker_mod):
    """The worker routes `knowledge.*` by glob, so match patterns the way Celery
    does."""
    from fnmatch import fnmatch

    assert "knowledge.purge" in worker_mod.celery_app.tasks
    routes = worker_mod.celery_app.conf.task_routes or {}
    queues = [
        route["queue"]
        for pattern, route in routes.items()
        if fnmatch("knowledge.purge", pattern)
    ]
    assert queues == ["knowledge_ingestion"]


def test_source_purge_deletes_only_that_source_in_its_org(purge):
    org, source = uuid4(), uuid4()

    purge.run_purge(_message("source", target_id=source, organisation_id=org))

    assert _RecordingRepo.calls == [("delete_source_chunks", str(org), str(source))]


def test_organisation_purge_deletes_chunks_and_budget_rows(purge, monkeypatch):
    org = uuid4()
    budget_deletes = []

    async def _delete_budget(session, *, organisation_id):
        budget_deletes.append(str(organisation_id))

    monkeypatch.setattr(purge, "delete_org_budget_rows", _delete_budget)

    purge.run_purge(_message("organisation", organisation_id=org))

    assert _RecordingRepo.calls == [("delete_org_chunks", str(org))]
    assert budget_deletes == [str(org)]  # F.4: purge must remove the budget rows too


def test_unknown_scope_is_terminal_and_deletes_nothing(purge):
    with pytest.raises(TerminalIngestionError):
        purge.run_purge(_message("everything"))

    assert _RecordingRepo.calls == []


def test_transient_ai_fault_is_raised_as_transient_for_retry(purge):
    _RecordingRepo.fail_with = TransientIngestionError("database connection reset")

    with pytest.raises(TransientIngestionError):
        purge.run_purge(_message("source", target_id=uuid4()))


def test_reconciler_deletes_rows_whose_source_is_no_longer_active(purge, monkeypatch):
    """Keyed on source id, not (source, version): a new version still being ingested
    is not yet 'current' in Django, and must not be deleted as an orphan."""
    org = uuid4()
    active = [str(uuid4()), str(uuid4())]

    async def _active_sources(organisation_id):
        return active

    monkeypatch.setattr(purge, "fetch_active_sources", _active_sources)

    removed = purge.reconcile_organisation(organisation_id=org)

    assert removed == 3
    assert _RecordingRepo.calls == [
        ("delete_orphaned_chunks", str(org), sorted(active))
    ]


def test_reconciler_alerts_when_deletions_exceed_the_threshold(
    purge, monkeypatch, caplog
):
    org = uuid4()

    async def _active_sources(organisation_id):
        return []

    monkeypatch.setattr(purge, "fetch_active_sources", _active_sources)
    monkeypatch.setattr(purge, "RECONCILE_ALERT_THRESHOLD", 2)

    with caplog.at_level(logging.WARNING):
        purge.reconcile_organisation(organisation_id=org)

    assert any("reconciler" in r.getMessage().lower() for r in caplog.records)
