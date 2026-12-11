"""Task 5.06 — Django internal HMAC verifier (RED).

Written before the code exists (CLAUDE.md section 4, step 4). Importing
`knowledge.internal_auth` fails until Appendix K.5 is incorporated; that
ModuleNotFoundError is the expected red state.

Option A (section 5.2): the canonical string is byte-for-byte the Phase 6 one,
`f"{METHOD}.{path}.{ts}.{nonce}.{sha256(body)}"`, HMAC-SHA256 with
`AI_INTERNAL_TOKEN`. These are Redis-free unit cases: the Redis nonce store is
replaced by an in-memory fake via monkeypatch, so replay is still exercised
without a running Redis. The shared JSON cross-suite vector checked by both the
Django and FastAPI suites is a GREEN-time artefact; here the Django verifier is
checked against the documented construction and the header names the AI client
must send.

Host-side run (from the repo root): scripts/run-backend-tests.ps1 knowledge/tests/test_internal_auth.py
"""

import hashlib
import hmac
import time

import pytest
from django.test import override_settings

from knowledge.internal_auth import (
    NONCE_HEADER,
    SIGNATURE_HEADER,
    TIMESTAMP_HEADER,
    InternalAuthError,
    verify_internal_request,
)

TOKEN = "shared-internal-token"  # noqa: S105 - test fixture
PATH = "/api/v1/knowledge/internal/jobs/11111111-1111-1111-1111-111111111111/status/"
BODY = b'{"extraction_status": "running"}'


class _FakeNonceStore:
    """SET NX EX semantics without Redis: first use wins, replay returns None."""

    def __init__(self):
        self.seen = set()

    def set(self, key, value, ex=None, nx=False):  # noqa: A003 - mirrors redis API
        if nx and key in self.seen:
            return None
        self.seen.add(key)
        return True


@pytest.fixture
def fake_nonce(monkeypatch):
    store = _FakeNonceStore()
    monkeypatch.setattr("knowledge.internal_auth._nonce_client", lambda: store)
    return store


def _sign(token, method, path, body, *, ts=None, nonce="nonce-1"):
    ts = int(time.time()) if ts is None else ts
    digest = hashlib.sha256(body).hexdigest()
    canonical = f"{method.upper()}.{path}.{ts}.{nonce}.{digest}".encode()
    signature = hmac.new(token.encode(), canonical, hashlib.sha256).hexdigest()
    return {
        TIMESTAMP_HEADER: str(ts),
        NONCE_HEADER: nonce,
        SIGNATURE_HEADER: signature,
    }


@pytest.mark.unit
def test_header_constants_match_the_ai_client_contract():
    assert TIMESTAMP_HEADER == "HTTP_X_SHARPPACE_TIMESTAMP"
    assert NONCE_HEADER == "HTTP_X_SHARPPACE_NONCE"
    assert SIGNATURE_HEADER == "HTTP_X_SHARPPACE_SIGNATURE"


@override_settings(AI_INTERNAL_TOKEN=TOKEN, KNOWLEDGE_INTERNAL_MAX_AGE_SECONDS=300)
@pytest.mark.unit
def test_valid_signature_is_accepted(fake_nonce):
    headers = _sign(TOKEN, "PATCH", PATH, BODY)
    verify_internal_request(method="PATCH", path=PATH, headers=headers, body=BODY)


@override_settings(AI_INTERNAL_TOKEN=TOKEN, KNOWLEDGE_INTERNAL_MAX_AGE_SECONDS=300)
@pytest.mark.unit
def test_tampered_body_is_rejected(fake_nonce):
    headers = _sign(TOKEN, "PATCH", PATH, BODY)
    with pytest.raises(InternalAuthError):
        verify_internal_request(method="PATCH", path=PATH, headers=headers, body=b"{}")


@override_settings(AI_INTERNAL_TOKEN=TOKEN, KNOWLEDGE_INTERNAL_MAX_AGE_SECONDS=300)
@pytest.mark.unit
def test_wrong_token_is_rejected(fake_nonce):
    headers = _sign("a-different-token", "PATCH", PATH, BODY)
    with pytest.raises(InternalAuthError):
        verify_internal_request(method="PATCH", path=PATH, headers=headers, body=BODY)


@override_settings(AI_INTERNAL_TOKEN=TOKEN, KNOWLEDGE_INTERNAL_MAX_AGE_SECONDS=300)
@pytest.mark.unit
def test_stale_timestamp_is_rejected(fake_nonce):
    headers = _sign(TOKEN, "PATCH", PATH, BODY, ts=int(time.time()) - 10_000)
    with pytest.raises(InternalAuthError):
        verify_internal_request(method="PATCH", path=PATH, headers=headers, body=BODY)


@override_settings(AI_INTERNAL_TOKEN=TOKEN, KNOWLEDGE_INTERNAL_MAX_AGE_SECONDS=300)
@pytest.mark.unit
def test_future_timestamp_is_rejected(fake_nonce):
    headers = _sign(TOKEN, "PATCH", PATH, BODY, ts=int(time.time()) + 60)
    with pytest.raises(InternalAuthError):
        verify_internal_request(method="PATCH", path=PATH, headers=headers, body=BODY)


@override_settings(AI_INTERNAL_TOKEN=TOKEN, KNOWLEDGE_INTERNAL_MAX_AGE_SECONDS=300)
@pytest.mark.unit
def test_missing_headers_are_rejected(fake_nonce):
    with pytest.raises(InternalAuthError):
        verify_internal_request(method="PATCH", path=PATH, headers={}, body=BODY)


@override_settings(AI_INTERNAL_TOKEN=TOKEN, KNOWLEDGE_INTERNAL_MAX_AGE_SECONDS=300)
@pytest.mark.unit
def test_replayed_nonce_is_rejected(fake_nonce):
    headers = _sign(TOKEN, "PATCH", PATH, BODY, nonce="replay-me")
    verify_internal_request(method="PATCH", path=PATH, headers=headers, body=BODY)
    with pytest.raises(InternalAuthError):
        verify_internal_request(method="PATCH", path=PATH, headers=headers, body=BODY)


@override_settings(AI_INTERNAL_TOKEN="", KNOWLEDGE_INTERNAL_MAX_AGE_SECONDS=300)
@pytest.mark.unit
def test_unconfigured_token_is_rejected(fake_nonce):
    headers = _sign(TOKEN, "PATCH", PATH, BODY)
    with pytest.raises(InternalAuthError):
        verify_internal_request(method="PATCH", path=PATH, headers=headers, body=BODY)
