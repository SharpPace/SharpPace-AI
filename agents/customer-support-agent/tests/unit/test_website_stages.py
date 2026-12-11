"""Task 7.02 wiring, AI side (Option A): website stages and page client (RED).

Written before the code exists (CLAUDE.md section 4, step 4). RED until the owner
incorporates docs/engineering/proposals/task-7.02-wiring-ai-proposal.md. Until then
these fail: the website branches still raise SourceNotEnabledError, post_page,
get_page_content, pages_failed and the per-chunk document id do not exist.

The stages are driven with in-process fakes: the Django client, the crawl, the
embedding provider, the budget and the chunk store. No Django process, Redis,
database, network or Bedrock call is made.

This file repeats some fakes from test_stages.py. A shared module is a follow-up.
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from uuid import uuid4

import httpx
import pytest

from src.modules.knowledge.embeddings.provider import EmbeddingResult
from src.modules.knowledge.ingestion import stages
from src.modules.knowledge.ingestion.crawl import CrawledPage, CrawlResult
from src.modules.knowledge.ingestion.django_client import (
    ContentTooLargeError,
    DjangoInternalClient,
    StatusUpdate,
    sign_request,
)
from src.modules.knowledge.ingestion.errors import (
    TerminalIngestionError,
    TransientIngestionError,
)
from src.modules.knowledge.ingestion.messages import IngestionJobMessage
from src.modules.knowledge.ingestion.schemas import ExtractedDocument


@pytest.fixture(autouse=True)
def _required_settings(monkeypatch):
    """get_settings() requires these; set them per test and clear the cache around
    it."""
    from src.infrastructure.config import get_settings

    monkeypatch.setenv("AI_INTERNAL_TOKEN", "unit-token-0123456789abcdef")
    monkeypatch.setenv("AI_BEDROCK_MODEL_ID", "us.anthropic.claude-sonnet-test-v1:0")
    monkeypatch.setenv("AI_BEDROCK_REGION", "eu-west-2")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


ENGINE = object()
TOKEN = "unit-token-0123456789abcdef"  # noqa: S105 (test fixture)
MODEL = "amazon.titan-embed-text-v2:0@1024"
SITE = "https://shop.example.com/"
FETCHED = datetime(2026, 12, 10, 10, 0, tzinfo=UTC)


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _message(**over) -> IngestionJobMessage:
    fields = {
        "schema_version": 1,
        "job_id": uuid4(),
        "organisation_id": uuid4(),
        "knowledge_base_id": uuid4(),
        "source_id": uuid4(),
        "document_id": None,
        "source_type": "website",
        "processing_version": 1,
        "embedding_model_key": MODEL,
        "correlation_id": uuid4(),
    }
    fields.update(over)
    return IngestionJobMessage(**fields)


def _website_payload(message, *, pages, verified=True, **over) -> dict:
    payload = {
        "organisation_id": str(message.organisation_id),
        "knowledge_base_id": str(message.knowledge_base_id),
        "source_id": str(message.source_id),
        "processing_version": message.processing_version,
        "display_title": "Shop",
        "fetched_at": None,
        "document": None,
        "website": {
            "source_url": SITE,
            "allowed_domains": ["shop.example.com"],
            "domain_verified": verified,
        },
        "pages": pages,
    }
    payload.update(over)
    return payload


def _page_entry(text: str, url: str):
    return {
        "id": str(uuid4()),
        "source_url": url,
        "content_sha256": _sha(text),
        "fetched_at": FETCHED.isoformat(),
    }


class FakeClient:
    """Stands in for DjangoInternalClient; records every call."""

    def __init__(self, payload, page_contents=None, post_errors=None):
        self.payload = payload
        self.page_contents = page_contents or {}
        self.post_errors = post_errors or {}
        self.status_updates: list[StatusUpdate] = []
        self.posted: list[dict] = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return None

    async def get_payload(self, job_id):
        return self.payload

    async def get_content(self, job_id, *, max_bytes):
        raise AssertionError("website jobs read pages, not the document content")

    async def get_page_content(self, job_id, document_id, *, max_bytes):
        return self.page_contents[document_id]

    async def post_page(self, job_id, *, source_url, content_sha256, text, fetched_at):
        if source_url in self.post_errors:
            raise self.post_errors[source_url]
        self.posted.append(
            {"source_url": source_url, "text": text, "sha": content_sha256}
        )
        return {"id": str(uuid4()), "duplicate": False}

    async def report_status(self, job_id, update):
        self.status_updates.append(update)


class _FakeSession:
    def __init__(self, *a, **k):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return None

    def begin(self):
        class _Tx:
            async def __aenter__(self_inner):
                return None

            async def __aexit__(self_inner, *exc):
                return None

        return _Tx()


class FakeRepo:
    calls: list[dict] = []

    def __init__(self, session):
        self.session = session

    async def find_embeddings_by_digest(self, **kwargs):
        return {}

    async def replace_source_chunks(self, **kwargs):
        FakeRepo.calls.append(kwargs)
        return len(kwargs["chunks"])


class FakeProvider:
    model_key = MODEL

    async def embed_batch(self, texts):
        return [EmbeddingResult(vector=[0.0] * 1024, input_tokens=5) for _ in texts]


def _install_store(monkeypatch):
    FakeRepo.calls = []

    async def allow(engine, **kwargs):
        return True

    monkeypatch.setattr(stages, "AsyncSession", _FakeSession)
    monkeypatch.setattr(stages, "ChunkRepository", FakeRepo)
    monkeypatch.setattr(stages, "reserve_embedding_tokens", allow)
    monkeypatch.setattr(stages, "get_embedding_provider", lambda: FakeProvider())


def _install_client(monkeypatch, client: FakeClient):
    monkeypatch.setattr(
        stages.DjangoInternalClient, "from_settings", classmethod(lambda cls: client)
    )


def _install_extract(monkeypatch):
    async def fake_extract(data, mime=""):
        return ExtractedDocument(text=data.decode("utf-8"), page_count=1)

    monkeypatch.setattr(stages, "extract_document", fake_extract)


# --- crawl stage --------------------------------------------------------------


@pytest.mark.unit
async def test_unverified_website_is_refused_before_any_crawl(monkeypatch):
    message = _message()
    client = FakeClient(_website_payload(message, pages=[], verified=False))
    _install_client(monkeypatch, client)

    def no_crawl(*args, **kwargs):
        raise AssertionError("crawl must not start for an unverified domain")

    monkeypatch.setattr(stages, "crawl_site", no_crawl)
    with pytest.raises(TerminalIngestionError) as excinfo:
        await stages.run_crawl_and_extract(message, engine=ENGINE)
    assert excinfo.value.error_code == "domain_unverified"


@pytest.mark.unit
async def test_crawl_posts_each_usable_page_and_reports_both_counts(monkeypatch):
    message = _message()
    client = FakeClient(_website_payload(message, pages=[]))
    _install_client(monkeypatch, client)
    _install_extract(monkeypatch)
    pages = (
        CrawledPage(
            url=SITE + "returns", fetched_at=FETCHED, body=b"Returns in 30 days."
        ),
        CrawledPage(
            url=SITE + "shipping", fetched_at=FETCHED, body=b"Ships in 2 days."
        ),
    )

    async def fake_crawl(start, **kwargs):
        return CrawlResult(pages=pages, pages_failed=1, pages_skipped=1)

    monkeypatch.setattr(stages, "crawl_site", fake_crawl)
    await stages.run_crawl_and_extract(message, engine=ENGINE)

    assert [p["source_url"] for p in client.posted] == [
        SITE + "returns",
        SITE + "shipping",
    ]
    assert all(p["sha"] == _sha(p["text"]) for p in client.posted)
    final = client.status_updates[-1]
    assert final.extraction_status == "succeeded"
    assert final.pages_processed == 2
    assert final.pages_failed == 2


@pytest.mark.unit
async def test_crawl_with_no_usable_page_is_terminal(monkeypatch):
    message = _message()
    client = FakeClient(_website_payload(message, pages=[]))
    _install_client(monkeypatch, client)
    _install_extract(monkeypatch)

    async def fake_crawl(start, **kwargs):
        return CrawlResult(pages=(), pages_failed=0, pages_skipped=3)

    monkeypatch.setattr(stages, "crawl_site", fake_crawl)
    with pytest.raises(stages.NoExtractableTextError):
        await stages.run_crawl_and_extract(message, engine=ENGINE)


@pytest.mark.unit
async def test_page_refused_by_django_counts_as_failed_and_the_crawl_continues(
    monkeypatch,
):
    message = _message()
    refused = SITE + "returns"
    client = FakeClient(
        _website_payload(message, pages=[]),
        post_errors={
            refused: TerminalIngestionError("django rejected the internal request")
        },
    )
    _install_client(monkeypatch, client)
    _install_extract(monkeypatch)
    pages = (
        CrawledPage(url=refused, fetched_at=FETCHED, body=b"Returns in 30 days."),
        CrawledPage(
            url=SITE + "shipping", fetched_at=FETCHED, body=b"Ships in 2 days."
        ),
    )

    async def fake_crawl(start, **kwargs):
        return CrawlResult(pages=pages, pages_failed=0, pages_skipped=0)

    monkeypatch.setattr(stages, "crawl_site", fake_crawl)
    await stages.run_crawl_and_extract(message, engine=ENGINE)

    assert [p["source_url"] for p in client.posted] == [SITE + "shipping"]
    assert client.status_updates[-1].pages_processed == 1
    assert client.status_updates[-1].pages_failed == 1


@pytest.mark.unit
async def test_transient_crawl_failure_propagates_for_retry(monkeypatch):
    message = _message()
    _install_client(monkeypatch, FakeClient(_website_payload(message, pages=[])))

    async def fake_crawl(start, **kwargs):
        raise TransientIngestionError("robots.txt unavailable")

    monkeypatch.setattr(stages, "crawl_site", fake_crawl)
    with pytest.raises(TransientIngestionError):
        await stages.run_crawl_and_extract(message, engine=ENGINE)


@pytest.mark.unit
async def test_website_payload_without_the_website_block_is_terminal(monkeypatch):
    message = _message()
    payload = _website_payload(message, pages=[])
    del payload["website"]
    _install_client(monkeypatch, FakeClient(payload))

    with pytest.raises(TerminalIngestionError):
        await stages.run_crawl_and_extract(message, engine=ENGINE)


# --- chunk stage --------------------------------------------------------------


@pytest.mark.unit
async def test_chunk_stage_writes_every_page_in_one_store_call_with_unique_indexes(
    monkeypatch,
):
    _install_store(monkeypatch)
    _install_extract(monkeypatch)
    message = _message()
    first = _page_entry("Returns are accepted for 30 days.", SITE + "returns")
    second = _page_entry("Shipping takes two working days.", SITE + "shipping")
    contents = {
        first["id"]: b"Returns are accepted for 30 days.",
        second["id"]: b"Shipping takes two working days.",
    }
    client = FakeClient(
        _website_payload(message, pages=[first, second]), page_contents=contents
    )
    _install_client(monkeypatch, client)

    await stages.run_chunk_and_embed(message, engine=ENGINE)

    assert len(FakeRepo.calls) == 1
    chunks = FakeRepo.calls[0]["chunks"]
    indexes = [c.index for c in chunks]
    assert indexes == list(range(len(chunks)))
    assert {c.document_id for c in chunks} == {first["id"], second["id"]}
    assert FakeRepo.calls[0].get("document_id") is None  # chunks carry their own ids
    assert client.status_updates[-1].embedding_status == "succeeded"
    assert client.status_updates[-1].chunk_count == len(chunks)


@pytest.mark.unit
async def test_chunk_stage_rejects_a_page_whose_hash_does_not_match(monkeypatch):
    _install_store(monkeypatch)
    _install_extract(monkeypatch)
    message = _message()
    page = _page_entry("Returns are accepted for 30 days.", SITE + "returns")
    client = FakeClient(
        _website_payload(message, pages=[page]),
        page_contents={page["id"]: b"Returns are accepted for 60 days."},
    )
    _install_client(monkeypatch, client)

    with pytest.raises(stages.ContentIntegrityError):
        await stages.run_chunk_and_embed(message, engine=ENGINE)
    assert FakeRepo.calls == []


@pytest.mark.unit
async def test_chunk_stage_refuses_a_payload_for_another_source(monkeypatch):
    _install_store(monkeypatch)
    message = _message()
    payload = _website_payload(message, pages=[], source_id=str(uuid4()))
    _install_client(monkeypatch, FakeClient(payload))

    with pytest.raises(TerminalIngestionError):
        await stages.run_chunk_and_embed(message, engine=ENGINE)


# --- page client --------------------------------------------------------------


def _client(handler) -> DjangoInternalClient:
    http = httpx.AsyncClient(
        transport=httpx.MockTransport(handler), follow_redirects=False
    )
    return DjangoInternalClient(base_url="http://django:8000", token=TOKEN, http=http)


@pytest.mark.unit
async def test_post_page_sends_unescaped_utf8_and_a_valid_signature():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = request.content
        seen["headers"] = dict(request.headers)
        seen["path"] = request.url.path
        return httpx.Response(201, json={"id": "x", "duplicate": False})

    text = "Café: returns in 30 days."
    job = str(uuid4())
    async with _client(handler) as client:
        result = await client.post_page(
            job,
            source_url=SITE,
            content_sha256=_sha(text),
            text=text,
            fetched_at=FETCHED.isoformat(),
        )

    assert result == {"id": "x", "duplicate": False}
    assert "Café".encode() in seen["body"]
    expected_body = json.dumps(
        json.loads(seen["body"]),
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    assert seen["body"] == expected_body
    expected_sig = sign_request(
        token=TOKEN,
        method="POST",
        path=seen["path"],
        timestamp=int(seen["headers"]["x-sharppace-timestamp"]),
        nonce=seen["headers"]["x-sharppace-nonce"],
        body=seen["body"],
    )
    assert seen["headers"]["x-sharppace-signature"] == expected_sig


@pytest.mark.unit
async def test_post_page_maps_a_conflict_to_a_terminal_error():
    async with _client(
        lambda r: httpx.Response(409, json={"error": "conflict"})
    ) as client:
        with pytest.raises(TerminalIngestionError):
            await client.post_page(
                str(uuid4()),
                source_url=SITE,
                content_sha256=_sha("x"),
                text="x",
                fetched_at=FETCHED.isoformat(),
            )


@pytest.mark.unit
async def test_get_page_content_streams_bytes_and_enforces_the_cap():
    async with _client(lambda r: httpx.Response(200, content=b"abc" * 10)) as client:
        assert await client.get_page_content(
            str(uuid4()), str(uuid4()), max_bytes=100
        ) == (b"abc" * 10)
    async with _client(lambda r: httpx.Response(200, content=b"abc" * 10)) as client:
        with pytest.raises(ContentTooLargeError):
            await client.get_page_content(str(uuid4()), str(uuid4()), max_bytes=5)


@pytest.mark.unit
def test_status_update_carries_pages_failed():
    update = StatusUpdate(
        extraction_status="succeeded", pages_processed=2, pages_failed=1
    )
    assert update.model_dump(exclude_none=True)["pages_failed"] == 1
