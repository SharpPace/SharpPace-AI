"""Task 7.01 — ingestion stage orchestration (Appendix E.2 / E.6, Slice A).

The stages wire the signed Django client, the vector store, the embedding
provider and the token budget together. These tests replace each collaborator
with an in-process fake, so no Django process, Redis, database or Bedrock call
is made. They assert the orchestration contract:

- a payload that disagrees with the queue message, or a content-hash mismatch,
  is terminal and never extracted;
- the crawl stage reports running then succeeded and writes nothing to the store;
- the chunk stage reuses stored vectors, embeds each distinct text once, maps
  provider and budget errors to the right retry class, and treats a store
  failure as transient;
- a failure report carries a code only, never content.
"""

from __future__ import annotations

import hashlib
import types
from uuid import uuid4

import pytest
from sqlalchemy.exc import SQLAlchemyError

from src.modules.knowledge.embeddings.provider import (
    EmbeddingProviderError,
    EmbeddingResult,
)
from src.modules.knowledge.ingestion import stages
from src.modules.knowledge.ingestion.errors import (
    TerminalIngestionError,
    TransientIngestionError,
)
from src.modules.knowledge.ingestion.messages import IngestionJobMessage
from src.modules.knowledge.ingestion.schemas import Chunk, ExtractedDocument

ENGINE = object()  # patched AsyncSession ignores it


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def make_message(source_type: str = "document", **over) -> IngestionJobMessage:
    kwargs = dict(
        schema_version=1,
        job_id=uuid4(),
        organisation_id=uuid4(),
        knowledge_base_id=uuid4(),
        source_id=uuid4(),
        source_type=source_type,
        processing_version=2,
        embedding_model_key="fake-embed@1024",
        correlation_id=uuid4(),
    )
    if source_type in ("document", "manual"):
        kwargs["document_id"] = uuid4()
    kwargs.update(over)
    return IngestionJobMessage(**kwargs)


def make_payload(message: IngestionJobMessage, *, content: bytes) -> dict:
    return {
        "organisation_id": str(message.organisation_id),
        "knowledge_base_id": str(message.knowledge_base_id),
        "source_id": str(message.source_id),
        "processing_version": message.processing_version,
        "document": {
            "id": str(message.document_id),
            "content_sha256": hashlib.sha256(content).hexdigest(),
            "mime_type": "text/plain",
            "file_name": "doc.txt",
        },
        "display_title": "Doc",
        "fetched_at": "2026-01-01T00:00:00Z",
    }


class FakeClient:
    def __init__(self, payload: dict, content: bytes) -> None:
        self._payload = payload
        self._content = content
        self.statuses: list = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def report_status(self, job_id, update):
        self.statuses.append(update)

    async def get_payload(self, job_id):
        return self._payload

    async def get_content(self, job_id, *, max_bytes):
        return self._content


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


class RecProvider:
    """Embedding provider that records its batches and returns per-text vectors."""

    def __init__(
        self, *, model_key: str = "fake-embed@1024", exc: Exception | None = None
    ):
        self.model_key = model_key
        self.dimension = 1024
        self.calls: list[list[str]] = []
        self._exc = exc

    async def embed_batch(self, texts: list[str]) -> list[EmbeddingResult]:
        self.calls.append(list(texts))
        if self._exc is not None:
            raise self._exc
        return [
            EmbeddingResult(vector=[float(len(t)), 1.0, 2.0, 3.0], input_tokens=1)
            for t in texts
        ]


def install(
    monkeypatch,
    *,
    payload: dict,
    content: bytes,
    cached: dict | None = None,
    provider: RecProvider | None = None,
    reserve: bool = True,
    replace_error: Exception | None = None,
    extracted: ExtractedDocument | None = None,
    chunks: list[Chunk] | None = None,
):
    rec = types.SimpleNamespace(
        client=FakeClient(payload, content),
        repo_init=0,
        replaced=[],
        reserve_tokens=[],
        extract_called=False,
    )

    monkeypatch.setattr(
        stages,
        "DjangoInternalClient",
        types.SimpleNamespace(from_settings=lambda: rec.client),
    )
    monkeypatch.setattr(
        stages,
        "get_settings",
        lambda: types.SimpleNamespace(
            ingest_max_document_bytes=25 * 1024 * 1024,
            chunk_target_tokens=600,
            chunk_overlap_ratio=0.15,
            embed_token_budget_per_org_per_day=2_000_000,
        ),
    )

    doc = extracted or ExtractedDocument(text="body text here", page_count=3, title="T")

    async def fake_extract(data, mime=""):
        rec.extract_called = True
        return doc

    monkeypatch.setattr(stages, "extract_document", fake_extract)
    monkeypatch.setattr(
        stages,
        "chunk_document",
        lambda document, *, citation_base, target_tokens, overlap_ratio: list(
            chunks or []
        ),
    )
    if provider is not None:
        monkeypatch.setattr(stages, "get_embedding_provider", lambda: provider)

    async def fake_reserve(engine, *, job_id, organisation_id, tokens, daily_limit):
        rec.reserve_tokens.append(tokens)
        return reserve

    monkeypatch.setattr(stages, "reserve_embedding_tokens", fake_reserve)
    monkeypatch.setattr(stages, "AsyncSession", lambda *a, **k: _FakeSession())

    cached_map = dict(cached or {})

    class FakeRepo:
        def __init__(self, session):
            rec.repo_init += 1

        async def find_embeddings_by_digest(
            self, *, organisation_id, model_key, digests
        ):
            return {d: v for d, v in cached_map.items() if d in digests}

        async def replace_source_chunks(self, **kwargs):
            if replace_error is not None:
                raise replace_error
            rec.replaced.extend(kwargs["chunks"])
            return len(kwargs["chunks"])

    monkeypatch.setattr(stages, "ChunkRepository", FakeRepo)
    return rec


# --- crawl stage -------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.security
async def test_payload_tenant_mismatch_is_terminal(monkeypatch):
    message = make_message("document")
    content = b"doc-bytes"
    payload = make_payload(message, content=content)
    payload["source_id"] = str(uuid4())  # a different tenant's source
    install(monkeypatch, payload=payload, content=content)
    with pytest.raises(TerminalIngestionError):
        await stages.run_crawl_and_extract(message, engine=ENGINE)


@pytest.mark.unit
@pytest.mark.security
async def test_integrity_failure_is_terminal_and_not_extracted(monkeypatch):
    message = make_message("document")
    payload = make_payload(message, content=b"the-real-bytes")
    rec = install(monkeypatch, payload=payload, content=b"tampered-bytes")
    with pytest.raises(stages.ContentIntegrityError):
        await stages.run_crawl_and_extract(message, engine=ENGINE)
    assert rec.extract_called is False


@pytest.mark.unit
async def test_crawl_writes_nothing(monkeypatch):
    message = make_message("document")
    content = b"doc-bytes"
    payload = make_payload(message, content=content)
    rec = install(
        monkeypatch,
        payload=payload,
        content=content,
        extracted=ExtractedDocument(text="hello world", page_count=4, title="T"),
    )
    await stages.run_crawl_and_extract(message, engine=ENGINE)

    assert [s.extraction_status for s in rec.client.statuses] == [
        "running",
        "succeeded",
    ]
    assert rec.client.statuses[-1].pages_processed == 4
    assert rec.repo_init == 0  # crawl touches no vector store


# --- chunk + embed stage -----------------------------------------------------


@pytest.mark.unit
async def test_reuse_cached_embeddings(monkeypatch):
    """A chunk whose text is already embedded reuses the stored vector; only the
    missing text is embedded."""
    message = make_message("document")
    content = b"doc-bytes"
    payload = make_payload(message, content=content)
    chunks = [
        Chunk(index=0, content="alpha", token_count=5, citation={"location": "a"}),
        Chunk(index=1, content="beta", token_count=7, citation={}),
        Chunk(index=2, content="alpha", token_count=5, citation={}),
    ]
    beta_vector = [9.0, 9.0, 9.0, 9.0]
    provider = RecProvider()
    rec = install(
        monkeypatch,
        payload=payload,
        content=content,
        cached={_digest("beta"): beta_vector},
        provider=provider,
        chunks=chunks,
    )

    await stages.run_chunk_and_embed(message, engine=ENGINE)

    assert provider.calls == [["alpha"]]  # beta was reused, alpha embedded once
    assert rec.reserve_tokens == [5]  # only the missing chunk's tokens
    fresh_alpha = [5.0, 1.0, 2.0, 3.0]
    assert [list(c.vector) for c in rec.replaced] == [
        fresh_alpha,
        beta_vector,
        fresh_alpha,
    ]


@pytest.mark.unit
async def test_duplicate_text_embedded_once(monkeypatch):
    message = make_message("document")
    content = b"doc-bytes"
    payload = make_payload(message, content=content)
    chunks = [
        Chunk(index=0, content="same", token_count=4, citation={}),
        Chunk(index=1, content="same", token_count=4, citation={}),
    ]
    provider = RecProvider()
    rec = install(
        monkeypatch, payload=payload, content=content, provider=provider, chunks=chunks
    )

    await stages.run_chunk_and_embed(message, engine=ENGINE)

    assert provider.calls == [["same"]]
    assert len(rec.replaced) == 2
    assert rec.replaced[0].vector == rec.replaced[1].vector


@pytest.mark.unit
async def test_budget_refusal_is_terminal(monkeypatch):
    message = make_message("document")
    content = b"doc-bytes"
    payload = make_payload(message, content=content)
    provider = RecProvider()
    install(
        monkeypatch,
        payload=payload,
        content=content,
        provider=provider,
        reserve=False,
        chunks=[Chunk(index=0, content="alpha", token_count=5, citation={})],
    )

    with pytest.raises(stages.EmbeddingBudgetExceededError):
        await stages.run_chunk_and_embed(message, engine=ENGINE)
    assert provider.calls == []  # nothing embedded when the budget refuses


@pytest.mark.unit
async def test_retryable_provider_error_is_transient(monkeypatch):
    message = make_message("document")
    content = b"doc-bytes"
    payload = make_payload(message, content=content)
    provider = RecProvider(exc=EmbeddingProviderError("throttled", retryable=True))
    install(
        monkeypatch,
        payload=payload,
        content=content,
        provider=provider,
        chunks=[Chunk(index=0, content="alpha", token_count=5, citation={})],
    )
    with pytest.raises(TransientIngestionError):
        await stages.run_chunk_and_embed(message, engine=ENGINE)


@pytest.mark.unit
async def test_rejected_provider_error_is_terminal(monkeypatch):
    message = make_message("document")
    content = b"doc-bytes"
    payload = make_payload(message, content=content)
    provider = RecProvider(exc=EmbeddingProviderError("bad request", retryable=False))
    install(
        monkeypatch,
        payload=payload,
        content=content,
        provider=provider,
        chunks=[Chunk(index=0, content="alpha", token_count=5, citation={})],
    )
    with pytest.raises(stages.EmbeddingFailedError):
        await stages.run_chunk_and_embed(message, engine=ENGINE)


@pytest.mark.unit
async def test_model_mismatch_is_terminal(monkeypatch):
    """A provider whose model differs from the queued job never embeds."""
    message = make_message("document", embedding_model_key="fake-embed@1024")
    content = b"doc-bytes"
    payload = make_payload(message, content=content)
    provider = RecProvider(model_key="other-model@1024")
    install(
        monkeypatch,
        payload=payload,
        content=content,
        provider=provider,
        chunks=[Chunk(index=0, content="alpha", token_count=5, citation={})],
    )
    with pytest.raises(stages.ModelMismatchError):
        await stages.run_chunk_and_embed(message, engine=ENGINE)
    assert provider.calls == []


@pytest.mark.unit
async def test_store_failure_is_transient(monkeypatch):
    message = make_message("document")
    content = b"doc-bytes"
    payload = make_payload(message, content=content)
    provider = RecProvider()
    install(
        monkeypatch,
        payload=payload,
        content=content,
        provider=provider,
        replace_error=SQLAlchemyError("db down"),
        chunks=[Chunk(index=0, content="alpha", token_count=5, citation={})],
    )
    with pytest.raises(TransientIngestionError):
        await stages.run_chunk_and_embed(message, engine=ENGINE)


@pytest.mark.unit
@pytest.mark.security
async def test_report_failure_sends_code_only(monkeypatch):
    """The failure report carries mark_failed and a truncated code, no content."""
    message = make_message("document")
    rec = install(monkeypatch, payload={}, content=b"")
    long_code = "x" * 100

    await stages.report_failure(message, error_code=long_code)

    assert len(rec.client.statuses) == 1
    update = rec.client.statuses[0]
    assert update.mark_failed is True
    assert update.failure_reason == long_code[:64]
    assert update.extraction_status is None
    assert update.chunking_status is None
    assert update.embedding_status is None
