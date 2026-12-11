"""Coverage audit, part 3: ingestion edge cases (Phase 7).

Error and refusal paths that earlier tests did not reach:

- failure codes for unknown exceptions;
- embedding-budget input validation and the organisation purge of budget rows;
- chunking: over-long words, no overlap, and overlap-only buffers;
- extraction: corrupt PDFs, unreadable pages, unopenable DOCX, DOCX tables;
- the signed Django client: malformed JSON, `from_settings`, interrupted streams and
  the active-sources answer;
- the crawler: a redirect with no target, a dropped connection, a robots.txt that
  leaves the allowed domains, and anchors without an href;
- the URL guard: unparseable URLs, the system resolver and non-address answers.

Helpers come from the earlier test modules, so there is one copy of each fake.
"""

from __future__ import annotations

import io
import ipaddress
import types
import zipfile
from uuid import uuid4

import httpx
import pytest
from docx import Document
from pydantic import SecretStr

from src.modules.knowledge.ingestion import budget, url_guard
from src.modules.knowledge.ingestion import crawl as crawl_mod
from src.modules.knowledge.ingestion import django_client as dc
from src.modules.knowledge.ingestion.chunk import _hard_wrap, chunk_document
from src.modules.knowledge.ingestion.django_client import DjangoInternalClient
from src.modules.knowledge.ingestion.errors import (
    TerminalIngestionError,
    TransientIngestionError,
    failure_code,
)
from src.modules.knowledge.ingestion.extract import (
    CorruptDocumentError,
    extract_document,
)
from src.modules.knowledge.ingestion.schemas import ExtractedDocument
from src.modules.knowledge.store.models import (
    EmbeddingTokenDay,
    EmbeddingTokenReservation,
)
from tests.unit.test_crawl import ALLOWED, SITE, _fetcher, _html, _no_sleep
from tests.unit.test_django_client import TOKEN, _make_client, _noop_sleep

JOB = "11111111-1111-4111-8111-111111111111"
ORG = "22222222-2222-4222-8222-222222222222"


# --- errors ----------------------------------------------------------------------


@pytest.mark.unit
def test_failure_code_redacts_unknown_exceptions():
    assert failure_code(RuntimeError("secret detail")) == "unexpected"
    assert failure_code(TransientIngestionError("x")) == "transient"


# --- embedding budget ------------------------------------------------------------


class _RecordingSession:
    def __init__(self) -> None:
        self.executed: list[tuple] = []

    async def execute(self, statement, params=None):
        self.executed.append((statement, params))


@pytest.mark.unit
def test_budget_identifiers_must_be_uuids():
    with pytest.raises(ValueError, match="job_id must be a UUID"):
        budget._uuid_text("not-a-uuid", "job_id")


@pytest.mark.unit
@pytest.mark.parametrize(
    ("tokens", "limit", "message"),
    [(-1, 10, "tokens"), (1, -1, "daily_limit")],
)
async def test_reserving_with_a_negative_amount_is_refused(tokens, limit, message):
    with pytest.raises(ValueError, match=message):
        await budget.reserve_embedding_tokens(
            object(),  # never reached: validation comes first
            job_id=uuid4(),
            organisation_id=uuid4(),
            tokens=tokens,
            daily_limit=limit,
        )


@pytest.mark.unit
@pytest.mark.security
async def test_purging_an_organisation_scopes_it_and_deletes_reservations_first():
    session = _RecordingSession()
    org = str(uuid4())

    await budget.delete_org_budget_rows(session, organisation_id=org)

    scope, reservations, days = session.executed
    assert "set_config('app.org_id'" in str(scope[0])
    assert scope[1] == {"org": org}
    assert EmbeddingTokenReservation.__tablename__ in str(reservations[0])
    assert EmbeddingTokenDay.__tablename__ in str(days[0])
    assert reservations[0].compile().params == {"organisation_id_1": org}
    assert days[0].compile().params == {"organisation_id_1": org}


# --- chunking --------------------------------------------------------------------


@pytest.mark.unit
def test_hard_wrap_of_nothing_is_nothing():
    assert _hard_wrap("", 10) == []


@pytest.mark.unit
def test_hard_wrap_flushes_pending_text_before_splitting_a_long_word():
    pieces = _hard_wrap("ab " + "x" * 25, max_tokens=2)  # 8 characters per piece
    assert all(len(piece) <= 8 for piece in pieces)
    assert pieces[0] == "ab"
    assert "".join(pieces).replace(" ", "") == "ab" + "x" * 25


@pytest.mark.unit
def test_without_overlap_each_paragraph_is_its_own_chunk():
    paragraphs = [
        "alpha beta gamma delta epsilon",
        "zeta eta theta iota kappa lamb",
        "mu nu xi omicron pi rho sigma t",
    ]
    document = ExtractedDocument(text="\n\n".join(paragraphs))

    chunks = chunk_document(
        document, citation_base={}, target_tokens=10, overlap_ratio=0.0
    )

    assert [chunk.content for chunk in chunks] == paragraphs


@pytest.mark.unit
def test_an_overlap_only_buffer_never_becomes_a_chunk():
    """Two headings in a row flush a buffer that holds only the carried-over tail."""
    paragraph = "alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu nu"
    text = f"# One\n\n{paragraph}\n\n# Two\n\n# Three\n\nlast"

    chunks = chunk_document(
        ExtractedDocument(text=text),
        citation_base={},
        target_tokens=20,
        overlap_ratio=0.5,
    )

    assert len(chunks) == 2
    assert chunks[0].content == paragraph
    assert chunks[1].content.endswith("last")


# --- extraction ------------------------------------------------------------------


@pytest.mark.unit
async def test_a_pdf_that_cannot_be_parsed_is_corrupt():
    with pytest.raises(CorruptDocumentError):
        await extract_document(b"%PDF-1.4\nthis is not a pdf")


@pytest.mark.unit
async def test_a_pdf_page_that_cannot_be_read_makes_the_document_corrupt(monkeypatch):
    class _Page:
        def extract_text(self):
            raise ValueError("bad page stream")

    class _Reader:
        def __init__(self, stream):
            self.is_encrypted = False
            self.pages = [_Page()]

    monkeypatch.setattr("pypdf.PdfReader", _Reader)

    with pytest.raises(CorruptDocumentError):
        await extract_document(b"%PDF-1.4 stub")


@pytest.mark.unit
async def test_a_docx_the_package_reader_cannot_open_is_corrupt(monkeypatch):
    import docx
    from docx.opc.exceptions import PackageNotFoundError

    def refuse(stream):
        raise PackageNotFoundError("no package")

    monkeypatch.setattr(docx, "Document", refuse)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("word/document.xml", "<w/>")

    with pytest.raises(CorruptDocumentError):
        await extract_document(buffer.getvalue())


@pytest.mark.unit
async def test_docx_tables_are_flattened_and_empty_rows_are_dropped():
    document = Document()
    document.add_paragraph("Intro paragraph")
    table = document.add_table(rows=3, cols=2)  # the third row stays empty
    for cell, value in zip(table.rows[0].cells, ("SKU", "Price"), strict=True):
        cell.text = value
    for cell, value in zip(table.rows[1].cells, ("A-1", "9.99"), strict=True):
        cell.text = value
    buffer = io.BytesIO()
    document.save(buffer)

    extracted = await extract_document(buffer.getvalue())

    assert extracted.text.splitlines() == ["Intro paragraph", "SKU\tPrice", "A-1\t9.99"]


# --- signed Django client --------------------------------------------------------


@pytest.mark.unit
async def test_get_payload_returns_the_json_object():
    async with _make_client(lambda r: httpx.Response(200, json={"a": 1})) as client:
        assert await client.get_payload(JOB) == {"a": 1}


@pytest.mark.unit
async def test_a_body_that_is_not_json_is_terminal():
    async with _make_client(lambda r: httpx.Response(200, content=b"<html>")) as client:
        with pytest.raises(TerminalIngestionError, match="not valid JSON"):
            await client.get_payload(JOB)


@pytest.mark.unit
async def test_a_json_body_that_is_not_an_object_is_terminal():
    async with _make_client(lambda r: httpx.Response(200, json=[1, 2])) as client:
        with pytest.raises(TerminalIngestionError, match="not an object"):
            await client.get_payload(JOB)


@pytest.mark.unit
@pytest.mark.security
async def test_from_settings_signs_against_the_core_api_and_refuses_redirects(
    monkeypatch,
):
    captured: dict = {}
    seen: dict = {}
    real_client = httpx.AsyncClient

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["signed"] = "x-sharppace-signature" in request.headers
        return httpx.Response(200, json={})

    def factory(**kwargs):
        captured.update(kwargs)
        return real_client(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(dc.httpx, "AsyncClient", factory)
    monkeypatch.setattr(
        dc,
        "get_settings",
        lambda: types.SimpleNamespace(
            ingest_per_request_timeout_s=7.5,
            core_api_base_url="http://django:8000/",
            internal_token=SecretStr(TOKEN),
        ),
    )

    async with DjangoInternalClient.from_settings() as client:
        await client.get_payload(JOB)

    assert captured == {"timeout": 7.5, "follow_redirects": False}
    assert seen["url"].startswith("http://django:8000/")
    assert "django:8000//" not in seen["url"]
    assert seen["signed"] is True


@pytest.mark.unit
async def test_an_interrupted_content_stream_is_transient(monkeypatch):
    monkeypatch.setattr(dc.asyncio, "sleep", _noop_sleep)

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadError("connection reset", request=request)

    async with _make_client(handler) as client:
        with pytest.raises(TransientIngestionError):
            await client.get_content(JOB, max_bytes=100)


@pytest.mark.unit
async def test_active_sources_returns_the_source_ids():
    body = {"sources": [{"source_id": "a"}, {"source_id": "b", "extra": 1}]}
    async with _make_client(lambda r: httpx.Response(200, json=body)) as client:
        assert await client.get_active_source_ids(ORG) == ["a", "b"]


@pytest.mark.unit
@pytest.mark.parametrize(
    "body",
    [
        {},
        {"sources": "nope"},
        {"sources": [1]},
        {"sources": [{"id": "x"}]},
        {"sources": [{"source_id": 5}]},
    ],
    ids=["missing", "not-a-list", "not-a-dict", "no-source-id", "id-not-a-string"],
)
async def test_a_malformed_active_sources_answer_is_terminal(body):
    async with _make_client(lambda r: httpx.Response(200, json=body)) as client:
        with pytest.raises(TerminalIngestionError):
            await client.get_active_source_ids(ORG)


# --- crawler ---------------------------------------------------------------------


async def _fetch(fetcher, path: str = "/page"):
    return await fetcher.get(
        f"https://{SITE}{path}",
        allowed_domains=ALLOWED,
        accept=lambda _content_type: True,
        max_bytes=1000,
    )


@pytest.mark.unit
async def test_a_redirect_without_a_location_is_refused():
    with pytest.raises(TerminalIngestionError, match="location"):
        await _fetch(_fetcher(lambda request: httpx.Response(302)))


@pytest.mark.unit
async def test_a_connection_that_times_out_is_transient():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("too slow", request=request)

    with pytest.raises(TransientIngestionError):
        await _fetch(_fetcher(handler))


@pytest.mark.unit
@pytest.mark.security
async def test_a_robots_file_that_leaves_the_allowed_domains_blocks_the_crawl():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.raw_path == b"/robots.txt":
            return httpx.Response(
                301, headers={"location": "https://other.example.net/robots.txt"}
            )
        return httpx.Response(
            200, headers={"content-type": "text/html"}, content=_html()
        )

    result = await crawl_mod.crawl_site(
        f"https://{SITE}/",
        allowed_domains=ALLOWED,
        fetcher=_fetcher(handler),
        sleep=_no_sleep,
    )

    assert result.pages == ()
    assert result.pages_skipped == 1


@pytest.mark.unit
def test_anchors_without_a_usable_href_are_ignored():
    body = b'<a class="x">no link</a><a name="top" href="/a">a</a><a href="">empty</a>'
    assert crawl_mod._extract_links(body) == ["/a"]


# --- URL guard -------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.security
@pytest.mark.parametrize("raw", ["http://[::1", "http://exa\x00mple.com/"])
def test_unparseable_urls_are_refused(raw):
    with pytest.raises(url_guard.UnsafeUrlError, match="not parseable"):
        url_guard.parse_url(raw)


@pytest.mark.unit
async def test_the_system_resolver_answers_for_localhost():
    answers = await url_guard._system_resolver("localhost", 80)
    assert answers
    assert all(ipaddress.ip_address(a).is_loopback for a in answers)


@pytest.mark.unit
@pytest.mark.security
async def test_a_resolver_answer_that_is_not_an_address_is_refused():
    async def resolver(host, port):
        return ["not-an-address"]

    with pytest.raises(url_guard.DnsResolutionError, match="unparseable"):
        await url_guard.resolve_public_addresses(
            "shop.example.com", 443, resolver=resolver
        )
