"""Coverage audit, part 5: website chunk-stage refusals (Task 7.02).

The chunk stage re-reads every stored page before it embeds anything. It must
refuse, as terminal and before any write, a job with no pages, a page entry that
is missing a field, and page bytes that are not UTF-8 even though their hash
matches. Fakes come from the main website-stage tests.
"""

from __future__ import annotations

import hashlib
from uuid import uuid4

import pytest

from src.modules.knowledge.ingestion import stages
from src.modules.knowledge.ingestion.errors import TerminalIngestionError
from tests.unit.test_website_stages import (
    ENGINE,
    SITE,
    FakeClient,
    FakeRepo,
    _install_client,
    _install_extract,
    _install_store,
    _message,
    _website_payload,
)


@pytest.fixture(autouse=True)
def _required_settings(monkeypatch):
    """get_settings() requires these; set them per test and clear the cache."""
    from src.infrastructure.config import get_settings

    monkeypatch.setenv("AI_INTERNAL_TOKEN", "unit-token-0123456789abcdef")
    monkeypatch.setenv("AI_BEDROCK_MODEL_ID", "us.anthropic.claude-sonnet-test-v1:0")
    monkeypatch.setenv("AI_BEDROCK_REGION", "eu-west-2")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _page(raw: bytes, **over) -> dict:
    entry = {
        "id": str(uuid4()),
        "source_url": SITE + "page",
        "content_sha256": hashlib.sha256(raw).hexdigest(),
        "fetched_at": None,
    }
    entry.update(over)
    return entry


@pytest.mark.unit
async def test_a_website_job_with_no_stored_pages_has_no_text(monkeypatch):
    _install_store(monkeypatch)
    _install_extract(monkeypatch)
    message = _message()
    _install_client(monkeypatch, FakeClient(_website_payload(message, pages=[])))

    with pytest.raises(stages.NoExtractableTextError, match="no stored pages"):
        await stages.run_chunk_and_embed(message, engine=ENGINE)

    assert FakeRepo.calls == []


@pytest.mark.unit
@pytest.mark.security
@pytest.mark.parametrize(
    "entry",
    [
        {"id": "p1", "content_sha256": "abc"},  # no source_url
        {"id": "p1", "source_url": SITE, "content_sha256": ""},  # empty hash
        {"source_url": SITE, "content_sha256": "abc"},  # no id
        "not-a-dict",
    ],
    ids=["no-url", "empty-hash", "no-id", "not-a-dict"],
)
async def test_a_malformed_page_entry_is_refused(monkeypatch, entry):
    _install_store(monkeypatch)
    _install_extract(monkeypatch)
    message = _message()
    _install_client(monkeypatch, FakeClient(_website_payload(message, pages=[entry])))

    with pytest.raises(TerminalIngestionError, match="malformed"):
        await stages.run_chunk_and_embed(message, engine=ENGINE)

    assert FakeRepo.calls == []


@pytest.mark.unit
@pytest.mark.security
async def test_page_bytes_that_are_not_utf8_fail_integrity_even_with_a_matching_hash(
    monkeypatch,
):
    _install_store(monkeypatch)
    _install_extract(monkeypatch)
    message = _message()
    raw = b"\xff\xfe\xfa not text"
    page = _page(raw)
    client = FakeClient(
        _website_payload(message, pages=[page]), page_contents={page["id"]: raw}
    )
    _install_client(monkeypatch, client)

    with pytest.raises(stages.ContentIntegrityError, match="UTF-8"):
        await stages.run_chunk_and_embed(message, engine=ENGINE)

    assert FakeRepo.calls == []
