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
        raise SourceNotEnabledError(
            "source type is not supported by the ingestion worker"
        )


def _check_payload_matches_message(
    payload: dict[str, Any], message: IngestionJobMessage
) -> None:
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
        if payload.get("document") is not None or not isinstance(
            payload.get("website"), dict
        ):
            raise TerminalIngestionError("payload does not match a website job")
        return
    document = payload.get("document")
    if not isinstance(document, dict) or str(document.get("id")) != str(
        message.document_id
    ):
        raise TerminalIngestionError(
            "payload document does not match the queue message"
        )


async def _load_document(
    client: DjangoInternalClient, message: IngestionJobMessage
) -> tuple[dict[str, Any], bytes]:
    """Fetch the payload and bytes of a document job, and verify tenant binding and
    integrity."""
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
            raise EmbeddingFailedError(
                "embedding provider rejected the request"
            ) from exc
        if len(results) != len(pending):
            raise EmbeddingFailedError(
                "embedding result count does not match the request"
            )
        fresh = {p.digest: r.vector for p, r in zip(pending, results, strict=True)}

    return [
        cached[p.digest] if p.digest in cached else fresh[p.digest] for p in prepared
    ]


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
        async with (
            AsyncSession(engine, expire_on_commit=False) as session,
            session.begin(),
        ):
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
    """Read every stored page of a website job, checking each hash against the
    payload."""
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
        data = await client.get_page_content(
            job_id, str(page["id"]), max_bytes=max_bytes
        )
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


async def _load_sources(
    client: DjangoInternalClient, message: IngestionJobMessage
) -> list[_Source]:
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


async def run_crawl_and_extract(
    message: IngestionJobMessage, *, engine: AsyncEngine
) -> None:
    # The crawl writes nothing to the store; engine is accepted for the worker's
    # uniform signature.
    del engine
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
            StatusUpdate(
                extraction_status="succeeded", pages_processed=extracted.page_count
            ),
        )


async def run_chunk_and_embed(
    message: IngestionJobMessage, *, engine: AsyncEngine
) -> None:
    _require_supported(message)  # refuse before any HTTP call
    settings = get_settings()
    job_id = str(message.job_id)
    async with DjangoInternalClient.from_settings() as client:
        sources = await _load_sources(client, message)

        await client.report_status(
            job_id,
            StatusUpdate(
                chunking_status="running", document_processing_state="chunking"
            ),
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
            StatusUpdate(
                embedding_status="running", document_processing_state="embedding"
            ),
        )
        vectors = await _vectors_for_chunks(engine, message, prepared, provider)
        await _write_processing_version(
            engine, message, prepared, vectors, provider.model_key
        )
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
