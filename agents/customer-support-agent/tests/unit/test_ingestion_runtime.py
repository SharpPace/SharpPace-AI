"""Coverage audit, part 4: purge, worker runtime and document-stage refusals.

- purge: the scoped session, identifier and schema refusals, the document scope,
  and the active-source lookup the reconciler uses;
- worker: refusing to start without a broker or a database URL, disposing the
  engine on every exit, reporting a failed job with the code only, and the purge
  task's retry, exhaustion and refusal paths;
- stages: an unsupported source type, a payload for another document, a document
  with no text, a provider that returns the wrong number of vectors, a document
  that yields no chunks, and the case where every vector is already stored.

Fakes come from the earlier tests (`install`, `_FakeSession`, `_payload`).
"""

from __future__ import annotations

import logging
import types
from contextlib import asynccontextmanager
from uuid import uuid4

import pytest
from pydantic import SecretStr
from sqlalchemy.pool import NullPool

from src.modules.knowledge.ingestion import purge as purge_mod
from src.modules.knowledge.ingestion import stages
from src.modules.knowledge.ingestion.errors import (
    TerminalIngestionError,
    TransientIngestionError,
)
from src.modules.knowledge.ingestion.schemas import Chunk, ExtractedDocument
from tests.unit.test_purge_consumer import _FakeSession
from tests.unit.test_stages import (
    ENGINE,
    RecProvider,
    _digest,
    install,
    make_message,
    make_payload,
)
from tests.unit.test_worker import _payload

DATABASE_URL = "postgresql+asyncpg://app:pw@db.test:5432/ai"


class _FakeEngine:
    def __init__(self) -> None:
        self.disposed = False

    async def dispose(self) -> None:
        self.disposed = True


class _ScopedSession:
    def __init__(self, engine, *, expire_on_commit) -> None:
        self.engine = engine
        self.expire_on_commit = expire_on_commit

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


def _database_settings():
    return types.SimpleNamespace(ai_database_url=SecretStr(DATABASE_URL))


# --- purge -----------------------------------------------------------------------


@pytest.mark.unit
async def test_the_purge_session_needs_a_database_url(monkeypatch):
    monkeypatch.setattr(
        purge_mod, "get_settings", lambda: types.SimpleNamespace(ai_database_url=None)
    )
    with pytest.raises(RuntimeError, match="AI_DATABASE_URL"):
        async with purge_mod._session_scope():
            pass


@pytest.mark.unit
async def test_the_purge_session_uses_a_nullpool_engine_and_disposes_it(monkeypatch):
    engine = _FakeEngine()
    created: dict = {}

    def fake_create(url, **kwargs):
        created.update(url=url, **kwargs)
        return engine

    monkeypatch.setattr(purge_mod, "get_settings", _database_settings)
    monkeypatch.setattr(purge_mod, "create_async_engine", fake_create)
    monkeypatch.setattr(purge_mod, "AsyncSession", _ScopedSession)

    async with purge_mod._session_scope() as session:
        assert session.engine is engine
        assert session.expire_on_commit is False
        assert engine.disposed is False

    assert engine.disposed is True
    assert created == {
        "url": DATABASE_URL,
        "poolclass": NullPool,
        "pool_pre_ping": True,
    }


@pytest.mark.unit
async def test_the_purge_session_disposes_the_engine_when_the_purge_fails(monkeypatch):
    engine = _FakeEngine()
    monkeypatch.setattr(purge_mod, "get_settings", _database_settings)
    monkeypatch.setattr(purge_mod, "create_async_engine", lambda url, **kw: engine)
    monkeypatch.setattr(purge_mod, "AsyncSession", _ScopedSession)

    with pytest.raises(ValueError, match="boom"):
        async with purge_mod._session_scope():
            raise ValueError("boom")

    assert engine.disposed is True


@pytest.mark.unit
@pytest.mark.security
@pytest.mark.parametrize("value", ["not-a-uuid", None, 12])
def test_a_purge_identifier_that_is_not_a_uuid_is_refused(value):
    with pytest.raises(TerminalIngestionError, match="not a UUID"):
        purge_mod._uuid_or_refuse(value)


@pytest.mark.unit
@pytest.mark.security
def test_a_purge_message_with_another_schema_version_is_refused():
    message = {
        "schema_version": 2,
        "organisation_id": str(uuid4()),
        "scope": "organisation",
        "target_id": None,
    }
    with pytest.raises(TerminalIngestionError, match="schema version"):
        purge_mod._parse(message)


@pytest.mark.unit
@pytest.mark.security
async def test_a_document_purge_deletes_only_that_document(monkeypatch):
    calls: list[tuple] = []

    class _Repo:
        def __init__(self, session):
            pass

        async def delete_document_chunks(self, *, organisation_id, document_id):
            calls.append((organisation_id, document_id))
            return 1

    @asynccontextmanager
    async def scope():
        yield _FakeSession()

    monkeypatch.setattr(purge_mod, "_session_scope", scope)
    monkeypatch.setattr(purge_mod, "ChunkRepository", _Repo)
    org, document = str(uuid4()), str(uuid4())

    await purge_mod._purge("document", org, document)

    assert calls == [(org, document)]


@pytest.mark.unit
async def test_the_reconciler_asks_django_which_sources_are_active(monkeypatch):
    asked: list[str] = []

    class _Client:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def get_active_source_ids(self, organisation_id):
            asked.append(organisation_id)
            return ["source-1"]

    monkeypatch.setattr(
        purge_mod, "DjangoInternalClient", types.SimpleNamespace(from_settings=_Client)
    )

    assert await purge_mod.fetch_active_sources("org-1") == ["source-1"]
    assert asked == ["org-1"]


# --- worker ----------------------------------------------------------------------


@pytest.mark.unit
def test_the_worker_refuses_to_start_without_a_broker(worker_mod, monkeypatch):
    monkeypatch.setattr(
        worker_mod,
        "get_settings",
        lambda: types.SimpleNamespace(celery_broker_url=None),
    )
    with pytest.raises(RuntimeError, match="AI_CELERY_BROKER_URL"):
        worker_mod._build_celery_app()


@pytest.mark.unit
async def test_the_worker_engine_needs_a_database_url(worker_mod, monkeypatch):
    monkeypatch.setattr(
        worker_mod, "get_settings", lambda: types.SimpleNamespace(ai_database_url=None)
    )
    with pytest.raises(RuntimeError, match="AI_DATABASE_URL"):
        async with worker_mod._engine_scope():
            pass


@pytest.mark.unit
async def test_the_worker_engine_is_disposed_even_when_the_stage_fails(
    worker_mod, monkeypatch
):
    engine = _FakeEngine()
    created: dict = {}

    def fake_create(url, **kwargs):
        created.update(url=url, **kwargs)
        return engine

    monkeypatch.setattr(worker_mod, "get_settings", _database_settings)
    monkeypatch.setattr(worker_mod, "create_async_engine", fake_create)

    with pytest.raises(ValueError, match="stage failed"):
        async with worker_mod._engine_scope() as yielded:
            assert yielded is engine
            raise ValueError("stage failed")

    assert engine.disposed is True
    assert created["poolclass"] is NullPool
    assert created["url"] == DATABASE_URL


@pytest.mark.unit
async def test_a_stage_runs_with_a_scoped_engine(worker_mod, monkeypatch):
    engine = object()
    calls: list[tuple] = []

    @asynccontextmanager
    async def scope():
        yield engine

    async def runner(message, *, engine):
        calls.append((message, engine))

    monkeypatch.setattr(worker_mod, "_engine_scope", scope)
    monkeypatch.setitem(worker_mod._STAGE_RUNNERS, "crawl_and_extract", runner)
    message = worker_mod.parse_message(_payload())

    await worker_mod._run_stage("crawl_and_extract", message)

    assert calls == [(message, engine)]


@pytest.mark.unit
def test_a_failed_job_is_reported_with_the_code_only(worker_mod, monkeypatch):
    sent: list[tuple] = []

    async def fake_report(message, *, error_code):
        sent.append((message, error_code))

    monkeypatch.setattr(worker_mod.stages, "report_failure", fake_report)
    message = worker_mod.parse_message(_payload())

    worker_mod._record_failure(message, "time_limit")

    assert sent == [(message, "time_limit")]


@pytest.mark.unit
@pytest.mark.security
def test_a_failed_failure_report_is_logged_without_the_error_detail(
    worker_mod, monkeypatch, caplog
):
    async def broken(message, *, error_code):
        raise RuntimeError("django said: token=hunter2")

    monkeypatch.setattr(worker_mod.stages, "report_failure", broken)
    message = worker_mod.parse_message(_payload())

    with caplog.at_level(logging.ERROR):
        worker_mod._record_failure(message, "unexpected")  # must not raise

    record = next(
        r
        for r in caplog.records
        if r.message == "knowledge.ingestion.failure_report_failed"
    )
    assert record.error_code == "unexpected"
    assert "hunter2" not in caplog.text


@pytest.mark.unit
def test_the_chunk_task_runs_its_stage(worker_mod, monkeypatch):
    calls: list[tuple] = []
    monkeypatch.setattr(
        worker_mod,
        "_run_task",
        lambda task, payload, stage: calls.append((payload, stage)),
    )
    payload = _payload()

    worker_mod.chunk_and_embed(payload)

    assert calls == [(payload, "chunk_and_embed")]


def _purge_message() -> dict:
    return {
        "schema_version": 1,
        "organisation_id": str(uuid4()),
        "scope": "organisation",
        "target_id": None,
    }


@pytest.mark.unit
def test_the_purge_task_runs_the_purge(worker_mod, monkeypatch):
    seen: list[dict] = []
    monkeypatch.setattr(worker_mod.purge_mod, "run_purge", seen.append)
    message = _purge_message()

    worker_mod.purge.run(**message)

    assert seen == [message]


def _fail_transient(message):
    raise TransientIngestionError("database unavailable")


@pytest.mark.unit
def test_the_purge_task_retries_a_transient_failure_with_backoff(
    worker_mod, monkeypatch
):
    class _Retry(Exception):
        pass

    retried: dict = {}

    def fake_retry(*, exc, countdown):
        retried.update(exc=exc, countdown=countdown)
        return _Retry()

    monkeypatch.setattr(worker_mod.purge_mod, "run_purge", _fail_transient)
    monkeypatch.setattr(worker_mod.purge, "retry", fake_retry)

    with pytest.raises(_Retry):
        worker_mod.purge.run(**_purge_message())

    assert isinstance(retried["exc"], TransientIngestionError)
    assert 0 <= retried["countdown"] <= worker_mod.BACKOFF_BASE_SECONDS


@pytest.mark.unit
def test_the_purge_task_gives_up_after_the_last_retry(worker_mod, monkeypatch, caplog):
    monkeypatch.setattr(worker_mod.purge_mod, "run_purge", _fail_transient)
    worker_mod.purge.push_request(retries=worker_mod.MAX_RETRIES)
    try:
        with caplog.at_level(logging.ERROR):
            worker_mod.purge.run(**_purge_message())  # must not raise
    finally:
        worker_mod.purge.pop_request()

    assert "knowledge.purge.transient_exhausted" in caplog.text


@pytest.mark.unit
@pytest.mark.security
def test_the_purge_task_logs_a_refused_message_and_deletes_nothing(
    worker_mod, monkeypatch, caplog
):
    def refuse(message):
        raise TerminalIngestionError("unknown purge scope")

    monkeypatch.setattr(worker_mod.purge_mod, "run_purge", refuse)

    with caplog.at_level(logging.ERROR):
        worker_mod.purge.run(**_purge_message())  # must not raise

    record = next(r for r in caplog.records if r.message == "knowledge.purge.refused")
    assert record.error_code == "terminal"
    assert record.scope == "organisation"


# --- document stages -------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.security
@pytest.mark.parametrize("stage", ["run_crawl_and_extract", "run_chunk_and_embed"])
async def test_an_unsupported_source_type_is_refused_before_any_work(stage):
    message = types.SimpleNamespace(source_type="faq")
    with pytest.raises(stages.SourceNotEnabledError):
        await getattr(stages, stage)(message, engine=ENGINE)


@pytest.mark.unit
@pytest.mark.security
async def test_a_payload_for_another_document_is_refused(monkeypatch):
    message = make_message("document")
    content = b"doc-bytes"
    payload = make_payload(message, content=content)
    payload["document"]["id"] = str(uuid4())  # same tenant, different document
    install(monkeypatch, payload=payload, content=content)

    with pytest.raises(TerminalIngestionError, match="document"):
        await stages.run_crawl_and_extract(message, engine=ENGINE)


@pytest.mark.unit
async def test_a_document_with_only_whitespace_has_no_extractable_text(monkeypatch):
    message = make_message("document")
    content = b"doc-bytes"
    install(
        monkeypatch,
        payload=make_payload(message, content=content),
        content=content,
        extracted=ExtractedDocument(text="  \n\t  ", page_count=1),
    )

    with pytest.raises(stages.NoExtractableTextError):
        await stages.run_crawl_and_extract(message, engine=ENGINE)


@pytest.mark.unit
async def test_a_document_that_yields_no_chunks_is_refused(monkeypatch):
    message = make_message("document")
    content = b"doc-bytes"
    install(
        monkeypatch,
        payload=make_payload(message, content=content),
        content=content,
        chunks=[],
    )

    with pytest.raises(stages.NoExtractableTextError, match="no chunks"):
        await stages.run_chunk_and_embed(message, engine=ENGINE)


class _ShortProvider(RecProvider):
    async def embed_batch(self, texts):
        return []  # one vector short for every request


@pytest.mark.unit
async def test_a_provider_that_returns_too_few_vectors_fails_the_job(monkeypatch):
    message = make_message("document")
    content = b"doc-bytes"
    install(
        monkeypatch,
        payload=make_payload(message, content=content),
        content=content,
        provider=_ShortProvider(),
        chunks=[Chunk(index=0, content="alpha", token_count=5, citation={})],
    )

    with pytest.raises(stages.EmbeddingFailedError, match="count"):
        await stages.run_chunk_and_embed(message, engine=ENGINE)


@pytest.mark.unit
async def test_when_every_vector_is_stored_nothing_is_embedded_or_charged(monkeypatch):
    message = make_message("document")
    content = b"doc-bytes"
    alpha, beta = [1.0, 1.0, 1.0, 1.0], [2.0, 2.0, 2.0, 2.0]
    provider = RecProvider()
    rec = install(
        monkeypatch,
        payload=make_payload(message, content=content),
        content=content,
        cached={_digest("alpha"): alpha, _digest("beta"): beta},
        provider=provider,
        chunks=[
            Chunk(index=0, content="alpha", token_count=5, citation={}),
            Chunk(index=1, content="beta", token_count=4, citation={}),
        ],
    )

    await stages.run_chunk_and_embed(message, engine=ENGINE)

    assert provider.calls == []
    assert rec.reserve_tokens == []
    assert [list(c.vector) for c in rec.replaced] == [alpha, beta]
