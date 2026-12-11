# Task 7.02 wiring: AI side (Option A proposal)

Status: APPROVED by the project owner. Decisions A1–A9 adopted at the recommended defaults (section 2). The owner incorporates the code; the assistant does not edit `ai/src` backend code. Nothing in `ai/src/` has been changed by the assistant.
Pairs with `task-7.02-wiring-django-proposal.md` (must be incorporated together: the AI side calls routes the Django side adds).
Branch: `phase-07`.

## 1. Sources consulted (CLAUDE.md section 8a)

| Source | What it says | How this proposal uses it |
|---|---|---|
| `amos-remote` `list_doc_sources` | Packs include AmosFastapi and AmosDrf. | Used AmosFastapi for the AI service. |
| AmosFastapi `amos-fastapi-async-db.md` | One session per independent task; never share an `AsyncSession` across `gather`; long external work goes to a worker, not a request; explicit commit boundaries. | Each stage opens its own session (`AsyncSession(engine)` with NullPool, as approved). No `gather` over sessions. The crawl and embedding run in the Celery worker, not an HTTP request. Consistent. |
| AmosFastapi `amos-fastapi-api-auth-contract.md` | `ok` / `message` / `results` envelope and Pydantic validation for front-end APIs. | Not applicable: these are internal AI-to-Django routes (see Django proposal D8). Pydantic validation (`StatusUpdate`, extra forbid) kept. |
| AmosFastapi `amos-fastapi-testing.md` | pytest-asyncio auto mode, `unit` / `integration` markers, mock only external services, show each red test failing for the right reason. | Matches the project's `test_website_stages.py` (fakes for the Django client, crawl, store and provider; no network). Red state reported in section 6. |
| AmosDrf `amos-drf-service-pattern.md` | Class with `run()`. | Not adopted; the approved module-level stage functions are kept (noted as a deliberate difference). |
| Project `CLAUDE.md` sections 2, 4, 6, 9 | Process, RR-A tenant isolation, SSRF rules, no secrets in logs. | Followed. Crawl SSRF and allowlist are already in `url_guard.py` and `crawl.py` (approved 7.02 Slice B.1). |
| Context7 `httpx` (pinned 0.29.0) | Not re-queried this turn. | No new httpx API. The calls used (`AsyncClient.request`, `stream`, `MockTransport`) are already in project code and tests. The earlier `URL.authority` error is the reason the pinned version is checked first. |
| Context7 `pydantic` (2.14.4) | Not re-queried this turn. | `StatusUpdate` adds one optional `int` field, the same pattern as the existing fields. |
| Existing project code (read in full this turn) | `stages.py`, `django_client.py`, `repository.py`, `crawl.py` (signatures), `extract.py` (HTML is supported by `_sniff` / `_extract_html`) | Base for every full file below. |

## 2. Decisions (adopted at the recommended defaults, owner approved)

| # | Decision | Default in this proposal | Why |
|---|---|---|---|
| A1 | Retire `test_website_refused_in_slice_a` in `ai/tests/unit/test_stages.py` | Replaced by `test_website_stages.py`. Not deleted by the assistant. | It asserts the Slice A refusal this change removes (CLAUDE.md section 4 item 9). Owner decision D1 in the Django proposal. |
| A2 | Crawl budget 100 s | `CRAWL_BUDGET_S = 100.0` in `stages.py` | Keeps the crawl below the worker's 150 s soft limit, with room for Django calls. |
| A3 | Global `ensure_ascii=False` in `_request` | Changed for all JSON bodies | Escaped non-ASCII can exceed Django's 2.5 MB body limit for a 512 KiB page (each non-ASCII character can be up to six bytes escaped). The signature covers the exact bytes, so correctness holds. Existing tests that compare exact bytes must be rerun. |
| A4 | Per-chunk `document_id` | `StoredChunk.document_id` (optional, last field). `replace_source_chunks(document_id=...)` becomes a default for chunks that carry none. | A website job writes chunks for many pages in one call. |
| A5 | Global chunk indexes across pages | Index = position in the combined list (0..n-1). | `_validate_chunks` requires unique indexes per processing version. |
| A6 | Refused pages | A page refused by Django or unextractable counts toward `pages_failed` and the crawl continues. | Pages are independent. One bad page should not fail the job. |
| A7 | Pages are re-read from Django in the chunk stage | `get_page_content` per page, with the hash checked against the payload. | Keeps the same integrity rule as documents (`ContentIntegrityError`). Django is the store of record. |
| A8 | Retries | Crawl posts are idempotent on (job, URL): a retried POST returns the stored page (Django proposal). Transient errors retry through `_with_retries`. | Safe redelivery. |
| A9 | `StatusUpdate.pages_failed` | Optional, `ge=0`. | Matches the Django serializer. |

## 3. Behaviour summary

- **Crawl stage, website:** report `running`; get the payload; refuse if `domain_verified` is false (`domain_unverified`, terminal, before any HTTP call); crawl with `PinnedFetcher` and `crawl_site` within `CrawlLimits(total_budget_s=100)`; for each crawled page, extract text (HTML), post it to Django, and count it. No usable page is terminal (`no_text`). Report `succeeded` with `pages_processed` = posted and `pages_failed` = crawl failures + skips + refused posts. Writes nothing to the vector store.
- **Chunk stage, website:** report `running`; get the payload; for each stored page, fetch the text, check the hash against the payload (`integrity`), chunk it with a citation of the page URL, and combine all chunks with globally unique indexes. Embed as before (cache, budget). Write one processing version in one store call with a `document_id` per chunk. Report `available`.
- **Chunk stage, document and manual:** unchanged in behaviour. The chunk's `document_id` is now carried on each chunk, not passed once for the whole call.
- **Errors:** transient errors propagate for retry. Terminal errors are raised and reported as the first failed stage. Nothing is logged with page text.

## 4. Files (full, flat)

### 4.1 `ai/src/modules/knowledge/ingestion/django_client.py`

```python
"""Signed client for the Django internal job endpoints (Option A, owner-confirmed).

Signing matches the Phase 6 verifier:
    canonical = f"{METHOD}.{path}.{timestamp}.{nonce}.{sha256(body)}"
    signature = HMAC-SHA256(AI_INTERNAL_TOKEN, canonical), lowercase hex
Sent as X-SharpPace-Timestamp, X-SharpPace-Nonce, X-SharpPace-Signature.
The query string is not signed, so these routes take no query parameters.

Retry policy: transport errors, timeouts, 429 and 5xx are transient and retried
with a short linear delay. Other 4xx responses are terminal and are not retried.
A retried page POST is safe: Django answers an identical (job, URL, hash) with 200.

JSON bodies are encoded with ensure_ascii=False so that page text fits within
Django's request size limit. The signature covers the exact bytes sent.

Task 7.09 adds `get_active_source_ids`, the signed read the nightly reconciler uses.
Task 7.02 adds `post_page` and `get_page_content` for website ingestion.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import secrets
import time
from typing import Any, Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field

from src.infrastructure.config import get_settings
from src.modules.knowledge.ingestion.errors import (
    TerminalIngestionError,
    TransientIngestionError,
)

# Must equal the constants in ai/src/modules/execution_context/dependencies.py
# (TIMESTAMP_HEADER, NONCE_HEADER, SIGNATURE_HEADER). Defined here rather than
# imported, so this client does not depend on the FastAPI dependency module.
TIMESTAMP_HEADER = "X-SharpPace-Timestamp"
NONCE_HEADER = "X-SharpPace-Nonce"
SIGNATURE_HEADER = "X-SharpPace-Signature"

_API_PREFIX = "/api/v1/knowledge/internal/jobs"
_ORG_API_PREFIX = "/api/v1/knowledge/internal/organisations"
_MAX_ATTEMPTS = 3
_RETRY_DELAY_SECONDS = 0.5


class ContentTooLargeError(TerminalIngestionError):
    error_code = "too_large"


class StatusUpdate(BaseModel):
    """Body of the signed status callback. Stages send running and succeeded only;
    the worker sends mark_failed. Codes and counts only, never content."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    extraction_status: Literal["running", "succeeded"] | None = None
    chunking_status: Literal["running", "succeeded"] | None = None
    embedding_status: Literal["running", "succeeded"] | None = None
    document_processing_state: (
        Literal["extracting", "chunking", "embedding", "available"] | None
    ) = None
    chunk_count: int | None = Field(default=None, ge=0)
    pages_processed: int | None = Field(default=None, ge=0)
    pages_failed: int | None = Field(default=None, ge=0)
    failure_reason: str | None = Field(default=None, max_length=64)
    mark_failed: bool = False


def sign_request(
    *, token: str, method: str, path: str, timestamp: int, nonce: str, body: bytes
) -> str:
    digest = hashlib.sha256(body).hexdigest()
    canonical = f"{method.upper()}.{path}.{timestamp}.{nonce}.{digest}".encode()
    return hmac.new(token.encode(), canonical, hashlib.sha256).hexdigest()


def _raise_for_status(response: httpx.Response) -> None:
    if response.status_code == 429 or response.status_code >= 500:
        raise TransientIngestionError("django returned a retryable status")
    if response.status_code >= 400:
        raise TerminalIngestionError("django rejected the internal request")


def _json_object(response: httpx.Response, what: str) -> dict[str, Any]:
    try:
        data = response.json()
    except ValueError as exc:
        raise TerminalIngestionError(f"{what} is not valid JSON") from exc
    if not isinstance(data, dict):
        raise TerminalIngestionError(f"{what} is not an object")
    return data


class DjangoInternalClient:
    def __init__(self, *, base_url: str, token: str, http: httpx.AsyncClient) -> None:
        self._base_url = base_url.rstrip("/")
        self._token = token
        self._http = http

    @classmethod
    def from_settings(cls) -> DjangoInternalClient:
        settings = get_settings()
        http = httpx.AsyncClient(
            timeout=settings.ingest_per_request_timeout_s,
            follow_redirects=False,
        )
        return cls(
            base_url=settings.core_api_base_url,
            token=settings.internal_token.get_secret_value(),
            http=http,
        )

    async def __aenter__(self) -> DjangoInternalClient:
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        await self._http.aclose()

    def _signed_headers(self, method: str, path: str, body: bytes) -> dict[str, str]:
        # A fresh timestamp and nonce for every attempt: a retry is a new request.
        timestamp = int(time.time())
        nonce = secrets.token_hex(16)
        headers = {
            TIMESTAMP_HEADER: str(timestamp),
            NONCE_HEADER: nonce,
            SIGNATURE_HEADER: sign_request(
                token=self._token,
                method=method,
                path=path,
                timestamp=timestamp,
                nonce=nonce,
                body=body,
            ),
        }
        if body:
            headers["Content-Type"] = "application/json"
        return headers

    async def _with_retries(self, operation):
        last_error: TransientIngestionError | None = None
        for attempt in range(_MAX_ATTEMPTS):
            try:
                return await operation()
            except TransientIngestionError as exc:
                last_error = exc
                await asyncio.sleep(_RETRY_DELAY_SECONDS * (attempt + 1))
        raise TransientIngestionError(
            "django internal endpoint unavailable"
        ) from last_error

    async def _request(
        self, method: str, path: str, *, json_body: dict[str, Any] | None = None
    ) -> httpx.Response:
        body = (
            b""
            if json_body is None
            else json.dumps(
                json_body, ensure_ascii=False, separators=(",", ":"), sort_keys=True
            ).encode("utf-8")
        )

        async def attempt() -> httpx.Response:
            try:
                response = await self._http.request(
                    method,
                    self._base_url + path,
                    content=body,
                    headers=self._signed_headers(method, path, body),
                )
            except httpx.TransportError as exc:
                raise TransientIngestionError("django unreachable") from exc
            _raise_for_status(response)
            return response

        return await self._with_retries(attempt)

    async def _stream_bytes(self, path: str, *, max_bytes: int) -> bytes:
        """Stream a signed GET body, failing closed once it exceeds max_bytes."""

        async def attempt() -> bytes:
            try:
                async with self._http.stream(
                    "GET",
                    self._base_url + path,
                    headers=self._signed_headers("GET", path, b""),
                ) as response:
                    _raise_for_status(response)
                    buffer = bytearray()
                    async for part in response.aiter_bytes():
                        buffer.extend(part)
                        if len(buffer) > max_bytes:
                            raise ContentTooLargeError("content exceeds the size limit")
                    return bytes(buffer)
            except httpx.TransportError as exc:
                raise TransientIngestionError(
                    "django content stream interrupted"
                ) from exc

        return await self._with_retries(attempt)

    async def get_payload(self, job_id: str) -> dict[str, Any]:
        response = await self._request("GET", f"{_API_PREFIX}/{job_id}/payload/")
        return _json_object(response, "payload")

    async def get_content(self, job_id: str, *, max_bytes: int) -> bytes:
        return await self._stream_bytes(f"{_API_PREFIX}/{job_id}/content/", max_bytes=max_bytes)

    async def get_page_content(self, job_id: str, document_id: str, *, max_bytes: int) -> bytes:
        """Stored text of one page of this website job (Option A)."""
        return await self._stream_bytes(
            f"{_API_PREFIX}/{job_id}/pages/{document_id}/content/", max_bytes=max_bytes
        )

    async def post_page(
        self,
        job_id: str,
        *,
        source_url: str,
        content_sha256: str,
        text: str,
        fetched_at: str,
    ) -> dict[str, Any]:
        """Store one crawled page under this website job. A retry is idempotent on the
        server. A refusal (409, 400) is terminal for this page only."""
        response = await self._request(
            "POST",
            f"{_API_PREFIX}/{job_id}/pages/",
            json_body={
                "source_url": source_url,
                "content_sha256": content_sha256,
                "text": text,
                "fetched_at": fetched_at,
            },
        )
        return _json_object(response, "page response")

    async def report_status(self, job_id: str, update: StatusUpdate) -> None:
        await self._request(
            "PATCH",
            f"{_API_PREFIX}/{job_id}/status/",
            json_body=update.model_dump(exclude_none=True),
        )

    async def get_active_source_ids(self, organisation_id: str) -> list[str]:
        """Source ids that the vector store should still hold (reconciler, §6.5)."""
        response = await self._request(
            "GET", f"{_ORG_API_PREFIX}/{organisation_id}/active-sources/"
        )
        data = _json_object(response, "active-sources")
        sources = data.get("sources")
        if not isinstance(sources, list):
            raise TerminalIngestionError("active-sources has no sources list")
        source_ids: list[str] = []
        for entry in sources:
            if not isinstance(entry, dict) or not isinstance(
                entry.get("source_id"), str
            ):
                raise TerminalIngestionError("active-sources entry is malformed")
            source_ids.append(entry["source_id"])
        return source_ids
```

### 4.2 `ai/src/modules/knowledge/store/repository.py`

```python
"""Tenant-scoped repository for the AI-service vector store (reviewed §6.2, RR-A).

The only query surface for knowledge_chunk and chunk_embedding. Every method:
- takes organisation_id as a required keyword argument, validated as a UUID;
- sets app.org_id for the current transaction, so PostgreSQL row-level security
  applies (set_config with is_local = true);
- filters on organisation_id explicitly, as defence in depth.

The caller owns the transaction: open it with session.begin(). Methods flush
but never commit. Methods refuse to run outside a transaction, because
set_config(..., true) would otherwise be lost at autocommit.

A chunk carries its own document_id (Option A, 7.02): a website job writes the
chunks of many pages in one call. A chunk without one takes the call's default.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy import and_, delete, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.modules.knowledge.store.models import EMBED_DIM, ChunkEmbedding, KnowledgeChunk


@dataclass(frozen=True, slots=True)
class StoredChunk:
    index: int
    content: str
    token_count: int
    citation: dict[str, Any]
    content_sha256: str
    vector: Sequence[float]
    document_id: str | None = None


@dataclass(frozen=True, slots=True)
class SearchHit:
    chunk_id: int
    source_id: str
    document_id: str | None
    content: str
    citation: dict[str, Any]
    content_sha256: str
    distance: float


def _uuid_text(value: object, field: str) -> str:
    try:
        return str(uuid.UUID(str(value)))
    except ValueError as exc:
        raise ValueError(f"{field} must be a UUID") from exc


def _validate_chunks(chunks: Sequence[StoredChunk]) -> None:
    indexes = [c.index for c in chunks]
    if len(set(indexes)) != len(indexes):
        raise ValueError("chunk indexes must be unique within one processing version")
    for c in chunks:
        if c.index < 0 or c.token_count < 0:
            raise ValueError("chunk index and token_count must be non-negative")
        if len(c.content_sha256) != 64:
            raise ValueError("content_sha256 must be a 64-character hex digest")
        if len(c.vector) != EMBED_DIM:
            raise ValueError(f"vector must have {EMBED_DIM} dimensions")


def _chunk_document_ids(chunks: Sequence[StoredChunk], default: str | None) -> list[str]:
    """One document id per chunk: the chunk's own, else the call's default."""
    ids: list[str] = []
    for c in chunks:
        raw = c.document_id if c.document_id is not None else default
        if raw is None:
            raise ValueError("every chunk needs a document_id")
        ids.append(_uuid_text(raw, "document_id"))
    return ids


class ChunkRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    def _require_transaction(self) -> None:
        if not self._session.in_transaction():
            raise RuntimeError(
                "ChunkRepository methods must run inside session.begin()"
            )

    async def _scope(self, organisation_id: str) -> None:
        # is_local = true: the setting lasts only for the current transaction.
        await self._session.execute(
            text("SELECT set_config('app.org_id', :org, true)"),
            {"org": organisation_id},
        )

    async def _delete_chunks(self, organisation_id: str, *conditions: Any) -> int:
        result = await self._session.execute(
            delete(KnowledgeChunk).where(
                KnowledgeChunk.organisation_id == organisation_id, *conditions
            )
        )
        return result.rowcount

    async def replace_source_chunks(
        self,
        *,
        organisation_id: object,
        knowledge_base_id: object,
        source_id: object,
        document_id: object | None = None,
        processing_version: int,
        model_key: str,
        chunks: Sequence[StoredChunk],
    ) -> int:
        """Write one processing version, then remove older versions of the source.

        Idempotent on redelivery: the same version is cleared first (embeddings
        cascade), so a repeated write replaces rather than duplicates. Returns the
        number of chunks written.
        """
        org = _uuid_text(organisation_id, "organisation_id")
        kb = _uuid_text(knowledge_base_id, "knowledge_base_id")
        src = _uuid_text(source_id, "source_id")
        default_doc = None if document_id is None else _uuid_text(document_id, "document_id")
        if processing_version < 1:
            raise ValueError("processing_version must be at least 1")
        if not model_key:
            raise ValueError("model_key is required")
        _validate_chunks(chunks)
        chunk_doc_ids = _chunk_document_ids(chunks, default_doc)
        self._require_transaction()
        await self._scope(org)

        await self._delete_chunks(
            org,
            KnowledgeChunk.source_id == src,
            KnowledgeChunk.processing_version == processing_version,
        )
        if not chunks:
            await self._session.flush()
            return 0

        await self._session.execute(
            insert(KnowledgeChunk),
            [
                {
                    "organisation_id": org,
                    "knowledge_base_id": kb,
                    "source_id": src,
                    "document_id": doc,
                    "processing_version": processing_version,
                    "chunk_index": c.index,
                    "chunker_version": "v1",
                    "content": c.content,
                    "content_sha256": c.content_sha256,
                    "token_count": c.token_count,
                    "citation": c.citation,
                }
                for c, doc in zip(chunks, chunk_doc_ids, strict=True)
            ],
        )

        # RETURNING order is not guaranteed by SQL, so map ids by chunk_index.
        rows = (
            await self._session.execute(
                select(KnowledgeChunk.id, KnowledgeChunk.chunk_index).where(
                    KnowledgeChunk.organisation_id == org,
                    KnowledgeChunk.source_id == src,
                    KnowledgeChunk.processing_version == processing_version,
                )
            )
        ).all()
        id_by_index = {row.chunk_index: row.id for row in rows}

        embedding_rows = [
            {
                "chunk_id": id_by_index[c.index],
                "organisation_id": org,
                "knowledge_base_id": kb,
                "model_key": model_key,
                "embedding": list(c.vector),
            }
            for c in chunks
        ]
        upsert = insert(ChunkEmbedding).values(embedding_rows)
        upsert = upsert.on_conflict_do_update(
            index_elements=["chunk_id", "model_key"],
            set_={
                "embedding": upsert.excluded.embedding,
                "organisation_id": upsert.excluded.organisation_id,
                "knowledge_base_id": upsert.excluded.knowledge_base_id,
            },
        )
        await self._session.execute(upsert)

        # Contract: drop older processing versions of this source only.
        await self._delete_chunks(
            org,
            KnowledgeChunk.source_id == src,
            KnowledgeChunk.processing_version < processing_version,
        )
        await self._session.flush()
        return len(chunks)

    async def find_embeddings_by_digest(
        self,
        *,
        organisation_id: object,
        model_key: str,
        digests: set[str],
    ) -> dict[str, list[float]]:
        """Return stored vectors for content hashes already embedded under model_key."""
        org = _uuid_text(organisation_id, "organisation_id")
        if not digests:
            return {}
        self._require_transaction()
        await self._scope(org)
        result = await self._session.execute(
            select(KnowledgeChunk.content_sha256, ChunkEmbedding.embedding)
            .join(ChunkEmbedding, ChunkEmbedding.chunk_id == KnowledgeChunk.id)
            .where(
                KnowledgeChunk.organisation_id == org,
                ChunkEmbedding.organisation_id == org,
                ChunkEmbedding.model_key == model_key,
                KnowledgeChunk.content_sha256.in_(sorted(digests)),
            )
        )
        return {sha: list(vector) for sha, vector in result.all()}

    async def search(
        self,
        *,
        organisation_id: object,
        query_vector: Sequence[float],
        model_key: str,
        knowledge_base_ids: Sequence[object],
        top_k: int,
        overfetch: int,
        ef_search: int = 80,
        max_scan_tuples: int = 20000,
        max_chunks_per_document: int = 2,
    ) -> list[SearchHit]:
        """Tenant-scoped similarity search (P7-OD7, P7-OD8).

        Over-fetches top_k * overfetch candidates by cosine distance, then
        applies, in order: content-hash dedup, max chunks per document, and the
        top_k cut. Labels ([S1..Sn]) are assigned by the caller after this.
        """
        org = _uuid_text(organisation_id, "organisation_id")
        kb_ids = sorted(
            {_uuid_text(k, "knowledge_base_id") for k in knowledge_base_ids}
        )
        if not kb_ids or top_k < 1 or overfetch < 1:
            return []
        if len(query_vector) != EMBED_DIM:
            raise ValueError(f"query_vector must have {EMBED_DIM} dimensions")
        self._require_transaction()
        await self._scope(org)

        # Session-local HNSW settings. Values are integers, validated by int().
        await self._session.execute(
            text(f"SET LOCAL hnsw.ef_search = {int(ef_search)}")
        )
        await self._session.execute(
            text("SET LOCAL hnsw.iterative_scan = relaxed_order")
        )
        await self._session.execute(
            text(f"SET LOCAL hnsw.max_scan_tuples = {int(max_scan_tuples)}")
        )

        distance = ChunkEmbedding.embedding.cosine_distance(list(query_vector))
        stmt = (
            select(KnowledgeChunk, distance.label("distance"))
            .join(
                ChunkEmbedding,
                and_(
                    ChunkEmbedding.chunk_id == KnowledgeChunk.id,
                    ChunkEmbedding.model_key == model_key,
                ),
            )
            .where(
                KnowledgeChunk.organisation_id == org,
                ChunkEmbedding.organisation_id == org,
                KnowledgeChunk.knowledge_base_id.in_(kb_ids),
                ChunkEmbedding.knowledge_base_id.in_(kb_ids),
            )
            .order_by(distance)
            .limit(top_k * overfetch)
        )
        rows = (await self._session.execute(stmt)).all()

        hits: list[SearchHit] = []
        seen_digests: set[str] = set()
        per_document: dict[str, int] = {}
        for chunk, dist in rows:
            if chunk.content_sha256 in seen_digests:
                continue
            document_key = chunk.document_id or chunk.source_id
            if per_document.get(document_key, 0) >= max_chunks_per_document:
                continue
            seen_digests.add(chunk.content_sha256)
            per_document[document_key] = per_document.get(document_key, 0) + 1
            hits.append(
                SearchHit(
                    chunk_id=chunk.id,
                    source_id=chunk.source_id,
                    document_id=chunk.document_id,
                    content=chunk.content,
                    citation=chunk.citation,
                    content_sha256=chunk.content_sha256,
                    distance=float(dist),
                )
            )
            if len(hits) == top_k:
                break
        return hits

    async def delete_source_chunks(
        self, *, organisation_id: object, source_id: object
    ) -> int:
        org = _uuid_text(organisation_id, "organisation_id")
        src = _uuid_text(source_id, "source_id")
        self._require_transaction()
        await self._scope(org)
        return await self._delete_chunks(org, KnowledgeChunk.source_id == src)

    async def delete_document_chunks(
        self, *, organisation_id: object, document_id: object
    ) -> int:
        org = _uuid_text(organisation_id, "organisation_id")
        doc = _uuid_text(document_id, "document_id")
        self._require_transaction()
        await self._scope(org)
        return await self._delete_chunks(org, KnowledgeChunk.document_id == doc)

    async def delete_org_chunks(self, *, organisation_id: object) -> int:
        org = _uuid_text(organisation_id, "organisation_id")
        self._require_transaction()
        await self._scope(org)
        return await self._delete_chunks(org)

    async def delete_orphaned_chunks(
        self, *, organisation_id: object, active_source_ids: Sequence[object]
    ) -> int:
        """Delete rows whose source is not in the active set (reconciler, §6.5).

        Keyed on source, not (source, version): a version still being ingested is
        not yet current in Django and must survive. Older versions of active
        sources are removed by replace_source_chunks, so they are not handled here.
        An empty active set deletes every row for the organisation.
        """
        org = _uuid_text(organisation_id, "organisation_id")
        active = sorted({_uuid_text(s, "source_id") for s in active_source_ids})
        self._require_transaction()
        await self._scope(org)
        if not active:
            return await self._delete_chunks(org)
        return await self._delete_chunks(org, KnowledgeChunk.source_id.not_in(active))
```

### 4.3 `ai/src/modules/knowledge/ingestion/stages.py`

```python
"""Ingestion stages for the knowledge queue (document, manual and website sources).

- run_crawl_and_extract: document and manual: fetch the payload and bytes, verify
  integrity, extract, and prove that usable text exists. Website: refuse an
  unverified domain, crawl within limits, extract each page, and post each usable
  page to Django. Neither writes to the vector store.
- run_chunk_and_embed: re-read the stored text (the document bytes, or each stored
  page), chunk it, reuse or create embeddings, and write one processing version
  in one store call, with a document id per chunk.

Stages report only running and succeeded. A terminal error is raised; the worker
reports it as failed, and Django marks the first non-succeeded stage failed.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.infrastructure.config import get_settings
from src.modules.knowledge.embeddings.dependencies import get_embedding_provider
from src.modules.knowledge.embeddings.provider import (
    EmbeddingProvider,
    EmbeddingProviderError,
)
from src.modules.knowledge.ingestion.budget import reserve_embedding_tokens
from src.modules.knowledge.ingestion.chunk import chunk_document
from src.modules.knowledge.ingestion.crawl import CrawlLimits, PinnedFetcher, crawl_site
from src.modules.knowledge.ingestion.django_client import (
    DjangoInternalClient,
    StatusUpdate,
)
from src.modules.knowledge.ingestion.errors import (
    TerminalIngestionError,
    TransientIngestionError,
)
from src.modules.knowledge.ingestion.extract import extract_document
from src.modules.knowledge.ingestion.messages import IngestionJobMessage
from src.modules.knowledge.ingestion.normalise import normalise_text
from src.modules.knowledge.ingestion.schemas import ExtractedDocument
from src.modules.knowledge.store.repository import ChunkRepository, StoredChunk

_SUPPORTED_SOURCE_TYPES = frozenset({"document", "manual", "website"})
CRAWL_BUDGET_S = 100.0  # below the worker's 150 s soft limit (Option A, decision A2)
_HTML_MIME = "text/html"


class SourceNotEnabledError(TerminalIngestionError):
    error_code = "source_type_not_enabled"


class DomainUnverifiedError(TerminalIngestionError):
    error_code = "domain_unverified"


class ContentIntegrityError(TerminalIngestionError):
    error_code = "integrity"


class NoExtractableTextError(TerminalIngestionError):
    error_code = "no_text"


class EmbeddingFailedError(TerminalIngestionError):
    error_code = "embedding_failed"


class EmbeddingBudgetExceededError(TerminalIngestionError):
    error_code = "embedding_budget_exceeded"


class ModelMismatchError(TerminalIngestionError):
    error_code = "model_mismatch"


@dataclass(frozen=True, slots=True)
class _Prepared:
    index: int
    content: str
    token_count: int
    citation: dict[str, Any]
    digest: str
    document_id: str


@dataclass(frozen=True, slots=True)
class _Source:
    """One text to chunk: the whole document, or one stored website page."""

    document_id: str
    citation: dict[str, Any]
    extracted: ExtractedDocument


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _require_supported(message: IngestionJobMessage) -> None:
    if message.source_type not in _SUPPORTED_SOURCE_TYPES:
        raise SourceNotEnabledError("source type is not supported by the ingestion worker")


def _check_payload_matches_message(payload: dict[str, Any], message: IngestionJobMessage) -> None:
    expected = {
        "organisation_id": str(message.organisation_id),
        "knowledge_base_id": str(message.knowledge_base_id),
        "source_id": str(message.source_id),
        "processing_version": message.processing_version,
    }
    for key, value in expected.items():
        if payload.get(key) != value:
            raise TerminalIngestionError("payload does not match the queue message")
    if message.source_type == "website":
        if payload.get("document") is not None or not isinstance(payload.get("website"), dict):
            raise TerminalIngestionError("payload does not match a website job")
        return
    document = payload.get("document")
    if not isinstance(document, dict) or str(document.get("id")) != str(message.document_id):
        raise TerminalIngestionError("payload document does not match the queue message")


async def _load_document(
    client: DjangoInternalClient, message: IngestionJobMessage
) -> tuple[dict[str, Any], bytes]:
    """Fetch the payload and bytes of a document job, and verify tenant binding and integrity."""
    payload = await client.get_payload(str(message.job_id))
    _check_payload_matches_message(payload, message)
    document = payload["document"]
    data = await client.get_content(
        str(message.job_id),
        max_bytes=get_settings().ingest_max_document_bytes,
    )
    if hashlib.sha256(data).hexdigest() != document.get("content_sha256"):
        raise ContentIntegrityError("content hash does not match the stored record")
    return payload, data


async def _extract(data: bytes, mime: str) -> ExtractedDocument:
    extracted = await extract_document(data, mime)
    text = normalise_text(extracted.text)
    if not text.strip():
        raise NoExtractableTextError("no usable text was extracted")
    return extracted.model_copy(update={"text": text})


def _citation_base(payload: dict[str, Any]) -> dict[str, Any]:
    document = payload["document"]
    file_name = document.get("file_name", "")
    return {
        "location": file_name,
        "title": payload.get("display_title") or file_name,
        "fetched_at": payload.get("fetched_at"),
    }


async def _vectors_for_chunks(
    engine: AsyncEngine,
    message: IngestionJobMessage,
    prepared: list[_Prepared],
    provider: EmbeddingProvider,
) -> list[list[float]]:
    """Return one vector per prepared chunk, in order.

    Reuses vectors already stored for this organisation and model (content hash
    match), so a refresh with unchanged text costs no embedding tokens. Embeds
    each distinct missing text once, after reserving budget for the job.
    """
    settings = get_settings()
    organisation_id = str(message.organisation_id)
    digests = {p.digest for p in prepared}

    async with AsyncSession(engine, expire_on_commit=False) as session, session.begin():
        cached = await ChunkRepository(session).find_embeddings_by_digest(
            organisation_id=organisation_id,
            model_key=provider.model_key,
            digests=digests,
        )

    to_embed: dict[str, _Prepared] = {}
    for p in prepared:
        if p.digest not in cached and p.digest not in to_embed:
            to_embed[p.digest] = p

    fresh: dict[str, list[float]] = {}
    if to_embed:
        pending = list(to_embed.values())
        tokens = sum(p.token_count for p in pending)
        allowed = await reserve_embedding_tokens(
            engine,
            job_id=str(message.job_id),
            organisation_id=organisation_id,
            tokens=tokens,
            daily_limit=settings.embed_token_budget_per_org_per_day,
        )
        if not allowed:
            raise EmbeddingBudgetExceededError("daily embedding budget reached")
        try:
            results = await provider.embed_batch([p.content for p in pending])
        except EmbeddingProviderError as exc:
            if exc.retryable:
                raise TransientIngestionError("embedding provider unavailable") from exc
            raise EmbeddingFailedError("embedding provider rejected the request") from exc
        if len(results) != len(pending):
            raise EmbeddingFailedError("embedding result count does not match the request")
        fresh = {p.digest: r.vector for p, r in zip(pending, results, strict=True)}

    return [cached[p.digest] if p.digest in cached else fresh[p.digest] for p in prepared]


async def _write_processing_version(
    engine: AsyncEngine,
    message: IngestionJobMessage,
    prepared: list[_Prepared],
    vectors: list[list[float]],
    model_key: str,
) -> None:
    rows = [
        StoredChunk(
            index=p.index,
            content=p.content,
            token_count=p.token_count,
            citation=p.citation,
            content_sha256=p.digest,
            vector=vector,
            document_id=p.document_id,
        )
        for p, vector in zip(prepared, vectors, strict=True)
    ]
    try:
        async with AsyncSession(engine, expire_on_commit=False) as session, session.begin():
            await ChunkRepository(session).replace_source_chunks(
                organisation_id=str(message.organisation_id),
                knowledge_base_id=str(message.knowledge_base_id),
                source_id=str(message.source_id),
                processing_version=message.processing_version,
                model_key=model_key,
                chunks=rows,
            )
    except SQLAlchemyError as exc:
        raise TransientIngestionError("chunk store unavailable") from exc


async def _crawl_pages(
    client: DjangoInternalClient, message: IngestionJobMessage, payload: dict[str, Any]
) -> None:
    """Crawl a verified website within limits, store each usable page in Django, and
    report the counts. A refused or unusable page is counted and the crawl continues."""
    website = payload["website"]
    if website.get("domain_verified") is not True:
        raise DomainUnverifiedError("the website domain has not been verified")
    job_id = str(message.job_id)
    result = await crawl_site(
        website["source_url"],
        allowed_domains=website["allowed_domains"],
        fetcher=PinnedFetcher(timeout_s=get_settings().ingest_per_request_timeout_s),
        limits=CrawlLimits(total_budget_s=CRAWL_BUDGET_S),
    )
    posted = 0
    refused = 0
    for page in result.pages:
        try:
            text = (await _extract(page.body, _HTML_MIME)).text
            await client.post_page(
                job_id,
                source_url=page.url,
                content_sha256=_sha256_text(text),
                text=text,
                fetched_at=page.fetched_at.isoformat(),
            )
        except TerminalIngestionError:
            refused += 1
            continue
        posted += 1
    if posted == 0:
        raise NoExtractableTextError("no usable page was stored")
    await client.report_status(
        job_id,
        StatusUpdate(
            extraction_status="succeeded",
            pages_processed=posted,
            pages_failed=result.pages_failed + result.pages_skipped + refused,
        ),
    )


async def _load_page_sources(
    client: DjangoInternalClient, message: IngestionJobMessage, payload: dict[str, Any]
) -> list[_Source]:
    """Read every stored page of a website job, checking each hash against the payload."""
    pages = payload.get("pages")
    if not isinstance(pages, list) or not pages:
        raise NoExtractableTextError("the website job has no stored pages")
    job_id = str(message.job_id)
    max_bytes = get_settings().ingest_max_document_bytes
    sources: list[_Source] = []
    for page in pages:
        if not isinstance(page, dict) or not all(
            page.get(key) for key in ("id", "source_url", "content_sha256")
        ):
            raise TerminalIngestionError("payload page is malformed")
        data = await client.get_page_content(job_id, str(page["id"]), max_bytes=max_bytes)
        if hashlib.sha256(data).hexdigest() != page["content_sha256"]:
            raise ContentIntegrityError("page content does not match its stored hash")
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ContentIntegrityError("page content is not UTF-8") from exc
        sources.append(
            _Source(
                document_id=str(page["id"]),
                citation={
                    "location": page["source_url"],
                    "title": payload.get("display_title") or page["source_url"],
                    "fetched_at": page.get("fetched_at"),
                },
                extracted=ExtractedDocument(text=text, page_count=1),
            )
        )
    return sources


async def _load_sources(client: DjangoInternalClient, message: IngestionJobMessage) -> list[_Source]:
    """The texts to chunk: one document, or every stored page of a website job."""
    if message.source_type == "website":
        payload = await client.get_payload(str(message.job_id))
        _check_payload_matches_message(payload, message)
        return await _load_page_sources(client, message, payload)
    payload, data = await _load_document(client, message)
    extracted = await _extract(data, payload["document"].get("mime_type", ""))
    return [
        _Source(
            document_id=str(message.document_id),
            citation=_citation_base(payload),
            extracted=extracted,
        )
    ]


def _prepare_chunks(sources: list[_Source], settings: Any) -> list[_Prepared]:
    """Chunk every source. Indexes run across all sources, so they are unique."""
    prepared: list[_Prepared] = []
    for source in sources:
        chunks = chunk_document(
            source.extracted,
            citation_base=source.citation,
            target_tokens=settings.chunk_target_tokens,
            overlap_ratio=settings.chunk_overlap_ratio,
        )
        for chunk in chunks:
            prepared.append(
                _Prepared(
                    index=len(prepared),
                    content=chunk.content,
                    token_count=chunk.token_count,
                    citation=chunk.citation,
                    digest=_sha256_text(chunk.content),
                    document_id=source.document_id,
                )
            )
    return prepared


async def run_crawl_and_extract(message: IngestionJobMessage, *, engine: AsyncEngine) -> None:
    del engine  # the crawl writes nothing to the store; accepted for the worker's uniform signature
    _require_supported(message)  # refuse before any HTTP call
    job_id = str(message.job_id)
    async with DjangoInternalClient.from_settings() as client:
        await client.report_status(job_id, StatusUpdate(extraction_status="running"))
        if message.source_type == "website":
            payload = await client.get_payload(job_id)
            _check_payload_matches_message(payload, message)
            await _crawl_pages(client, message, payload)
            return
        payload, data = await _load_document(client, message)
        extracted = await _extract(data, payload["document"].get("mime_type", ""))
        await client.report_status(
            job_id,
            StatusUpdate(extraction_status="succeeded", pages_processed=extracted.page_count),
        )


async def run_chunk_and_embed(message: IngestionJobMessage, *, engine: AsyncEngine) -> None:
    _require_supported(message)  # refuse before any HTTP call
    settings = get_settings()
    job_id = str(message.job_id)
    async with DjangoInternalClient.from_settings() as client:
        sources = await _load_sources(client, message)

        await client.report_status(
            job_id,
            StatusUpdate(chunking_status="running", document_processing_state="chunking"),
        )
        prepared = _prepare_chunks(sources, settings)
        if not prepared:
            raise NoExtractableTextError("no chunks were produced")
        await client.report_status(
            job_id,
            StatusUpdate(chunking_status="succeeded", chunk_count=len(prepared)),
        )

        provider = get_embedding_provider()
        if provider.model_key != message.embedding_model_key:
            raise ModelMismatchError("embedding model differs from the queued job")

        await client.report_status(
            job_id,
            StatusUpdate(embedding_status="running", document_processing_state="embedding"),
        )
        vectors = await _vectors_for_chunks(engine, message, prepared, provider)
        await _write_processing_version(engine, message, prepared, vectors, provider.model_key)
        await client.report_status(
            job_id,
            StatusUpdate(
                embedding_status="succeeded",
                document_processing_state="available",
                chunk_count=len(prepared),
            ),
        )


async def report_failure(message: IngestionJobMessage, *, error_code: str) -> None:
    """Called by the worker. Django marks the first non-succeeded stage failed."""
    async with DjangoInternalClient.from_settings() as client:
        await client.report_status(
            str(message.job_id),
            StatusUpdate(mark_failed=True, failure_reason=error_code[:64]),
        )
```

## 5. Dependencies, database and security impact

- **No new dependencies.** `crawl.py`, `url_guard.py` and `extract.py` (HTML) are already approved (7.02 Slice B.1 and Phase 7 extraction).
- **Vector store:** no schema change. `document_id` was already a column on `knowledge_chunk`; the change only sets it per chunk. `knowledge_chunk` unique and index constraints are unchanged.
- **Security:** the crawl runs only after the Django-side `domain_verified` check, and `crawl_site` applies the allowlist, redirect validation and private-address blocking (7.02 Slice B.1). Page text is never logged; errors carry codes only. Hashes are checked on both the write and the read path.
- **Signing:** unchanged. The new routes use the same canonical string. `ensure_ascii=False` changes bytes only for non-ASCII content, and the signature is computed over the bytes sent.

## 6. Test mapping and red-phase results

Tests written this turn (not in the repo baseline before this change):

| File | Test | Behaviour | Expected before wiring | Expected after wiring |
|---|---|---|---|---|
| `ai/tests/unit/test_website_stages.py` | `test_unverified_website_is_refused_before_any_crawl` | `domain_unverified` before any crawl | FAIL (no `crawl_site`) | PASS |
| | `test_crawl_posts_each_usable_page_and_reports_both_counts` | posts pages; `pages_processed` 2, `pages_failed` 2 | FAIL | PASS |
| | `test_crawl_with_no_usable_page_is_terminal` | `no_text` when nothing posted | FAIL | PASS |
| | `test_page_refused_by_django_counts_as_failed_and_the_crawl_continues` | refused page counted; crawl continues | FAIL | PASS |
| | `test_transient_crawl_failure_propagates_for_retry` | transient error not swallowed | FAIL | PASS |
| | `test_website_payload_without_the_website_block_is_terminal` | terminal on malformed website payload | PASS (wrong reason: refused as Slice A) | PASS (right reason) |
| | `test_chunk_stage_writes_every_page_in_one_store_call_with_unique_indexes` | one store call; unique global indexes; per-chunk `document_id` | FAIL (`SourceNotEnabledError`) | PASS |
| | `test_chunk_stage_rejects_a_page_whose_hash_does_not_match` | `integrity` on hash mismatch; no store write | FAIL (`SourceNotEnabledError`) | PASS |
| | `test_chunk_stage_refuses_a_payload_for_another_source` | terminal on source mismatch | PASS (wrong reason: refused as Slice A) | PASS (right reason) |
| | `test_post_page_sends_unescaped_utf8_and_a_valid_signature` | `ensure_ascii=False` body; valid signature | FAIL (no `post_page`) | PASS |
| | `test_post_page_maps_a_conflict_to_a_terminal_error` | 409 is terminal | FAIL | PASS |
| | `test_get_page_content_streams_bytes_and_enforces_the_cap` | bytes returned; cap enforced | FAIL | PASS |
| | `test_status_update_carries_pages_failed` | `pages_failed` accepted | FAIL (extra forbidden) | PASS |

**Actual run this turn, before implementation (RED):** `scripts/run-ai-tests.ps1 tests/unit/test_website_stages.py --no-cov -v`: **11 failed, 2 passed.**

The two passing tests are not valid guards yet. Both currently pass because `_require_supported` raises `SourceNotEnabledError` for website sources first, before the payload check runs. They become real guards only after wiring, and the table above records that.

Failure reasons, as reported by pytest:
- `has no attribute 'crawl_site'` (5 tests): the stage module does not import the crawl.
- `SourceNotEnabledError: website ingestion is delivered in Slice B` (2 tests): the Slice A refusal.
- `'DjangoInternalClient' object has no attribute 'post_page'` (2 tests), and `'get_page_content'` (1 test).
- `StatusUpdate ... pages_failed: Extra inputs are not permitted` (1 test).

Other suites to rerun after incorporation: `test_stages.py` (including the retired `test_website_refused_in_slice_a`, which the owner must approve retiring, decision A1), `test_django_client.py` (exact body bytes after the `ensure_ascii` change, decision A3), and the Postgres-backed `ai/tests/integration/test_repository.py` and `test_repository_isolation.py` (the `replace_source_chunks` signature change and the per-chunk `document_id`, decision A4). The two integration suites need the repo-root `.env` and Compose Postgres, so they run through `scripts/run-ai-tests.ps1` only.

Known gap, flagged for the owner: `test_stages.py` and `test_website_stages.py` repeat some fakes. Moving them to a shared module is a follow-up (§5a). `backend/app/knowledge/tests/test_internal_callback.py` has its own signing helper, which should move to `helpers.sign_internal` as a follow-up.

## 7. Sequence for incorporation

1. Owner approves the Django proposal and this AI proposal, and decides D1 to D8 and A1 to A9.
2. Owner incorporates the Django side and migration `0003` (the migration is applied by the owner, not generated by the assistant).
3. Owner incorporates the AI side.
4. Assistant reruns the Django knowledge suite (`scripts/run-backend-tests.ps1 knowledge/tests/test_website_pages.py -v`) and the AI suite (`scripts/run-ai-tests.ps1 tests/unit/test_website_stages.py -v`, then the full AI suite with coverage), and reports the actual numbers.
5. If a test fails because of implementation, the assistant proposes a corrected full file and waits (CLAUDE.md section 4 item 8).
6. Task status in `docs/engineering/task-status.md` changes only after the full run passes, in the same change (CLAUDE.md section 9).

APPROVED — OWNER TO INCORPORATE. Incorporate together with the Django proposal. Assistant reruns the tests after incorporation and reports the actual results.
