"""Task 7.01 — signed client for the Django internal job endpoints (Appendix E.1 / E.6).

The client signs every request with the Phase 6 scheme byte-for-byte:
    canonical = f"{METHOD}.{path}.{timestamp}.{nonce}.{sha256(body)}"
    signature = HMAC-SHA256(token, canonical)  lowercase hex
Transport errors, timeouts, 429 and 5xx are transient and retried with a fresh
timestamp and nonce each attempt; other 4xx are terminal and not retried. The
content stream is capped: an oversize body is terminal.

These tests drive the client through an httpx.MockTransport, so no network or
Django process is involved. asyncio.sleep is neutralised to keep retries fast.
"""

from __future__ import annotations

import hashlib
import hmac

import httpx
import pytest

from src.modules.knowledge.ingestion import django_client as dc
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

TOKEN = "unit-token-0123456789abcdef"  # noqa: S105 (test fixture)


def _make_client(handler) -> DjangoInternalClient:
    transport = httpx.MockTransport(handler)
    http = httpx.AsyncClient(transport=transport, follow_redirects=False)
    return DjangoInternalClient(base_url="http://django:8000", token=TOKEN, http=http)


async def _noop_sleep(*args, **kwargs) -> None:
    return None


@pytest.mark.unit
@pytest.mark.security
def test_signature_matches_phase6_vectors():
    """The signing primitive reproduces the documented canonical string exactly."""
    body = b'{"mark_failed":true}'
    sig = sign_request(
        token=TOKEN,
        method="patch",
        path="/p/",
        timestamp=1700000000,
        nonce="nn",
        body=body,
    )
    canonical = f"PATCH./p/.1700000000.nn.{hashlib.sha256(body).hexdigest()}".encode()
    expected = hmac.new(TOKEN.encode(), canonical, hashlib.sha256).hexdigest()
    assert sig == expected


@pytest.mark.unit
@pytest.mark.security
async def test_client_signs_requests_like_the_verifier():
    """Headers the client sends verify under the same canonical string and token."""
    seen: dict[str, bool] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        ts = int(request.headers["X-SharpPace-Timestamp"])
        nonce = request.headers["X-SharpPace-Nonce"]
        sig = request.headers["X-SharpPace-Signature"]
        body = request.content
        canonical = (
            f"{request.method}.{request.url.path}.{ts}.{nonce}."
            f"{hashlib.sha256(body).hexdigest()}"
        ).encode()
        expected = hmac.new(TOKEN.encode(), canonical, hashlib.sha256).hexdigest()
        seen["ok"] = hmac.compare_digest(sig, expected)
        return httpx.Response(200)

    async with _make_client(handler) as client:
        await client.report_status("job-1", StatusUpdate(extraction_status="running"))
    assert seen["ok"] is True


@pytest.mark.unit
@pytest.mark.security
async def test_retry_uses_fresh_nonce(monkeypatch):
    """Each retry is a new request: a fresh nonce (and timestamp) every attempt."""
    monkeypatch.setattr(dc.asyncio, "sleep", _noop_sleep)
    nonces: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        nonces.append(request.headers["X-SharpPace-Nonce"])
        return httpx.Response(503) if len(nonces) < 3 else httpx.Response(200)

    async with _make_client(handler) as client:
        await client.report_status("job-1", StatusUpdate(chunking_status="succeeded"))
    assert len(nonces) == 3
    assert len(set(nonces)) == 3


@pytest.mark.unit
async def test_4xx_is_terminal_and_not_retried(monkeypatch):
    monkeypatch.setattr(dc.asyncio, "sleep", _noop_sleep)
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(404)

    async with _make_client(handler) as client:
        with pytest.raises(TerminalIngestionError):
            await client.report_status(
                "job-1", StatusUpdate(mark_failed=True, failure_reason="x")
            )
    assert calls["n"] == 1


@pytest.mark.unit
async def test_5xx_is_retried_then_transient(monkeypatch):
    monkeypatch.setattr(dc.asyncio, "sleep", _noop_sleep)
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(500)

    async with _make_client(handler) as client:
        with pytest.raises(TransientIngestionError):
            await client.report_status(
                "job-1", StatusUpdate(extraction_status="running")
            )
    assert calls["n"] == 3  # _MAX_ATTEMPTS


@pytest.mark.unit
async def test_429_is_retried(monkeypatch):
    monkeypatch.setattr(dc.asyncio, "sleep", _noop_sleep)
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(429)

    async with _make_client(handler) as client:
        with pytest.raises(TransientIngestionError):
            await client.report_status(
                "job-1", StatusUpdate(extraction_status="running")
            )
    assert calls["n"] == 3


@pytest.mark.unit
@pytest.mark.security
async def test_content_over_limit_is_terminal():
    """The content stream stops and fails terminally once the cap is exceeded."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"x" * 100)

    async with _make_client(handler) as client:
        with pytest.raises(ContentTooLargeError):
            await client.get_content("job-1", max_bytes=10)


@pytest.mark.unit
async def test_transport_error_is_transient(monkeypatch):
    monkeypatch.setattr(dc.asyncio, "sleep", _noop_sleep)

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("unreachable")

    async with _make_client(handler) as client:
        with pytest.raises(TransientIngestionError):
            await client.get_payload("job-1")
