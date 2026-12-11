"""Task 8.09 - shared signed internal-request auth in core (RED).

The signing and verification code moves out of `knowledge` so the `integrations` app can
reuse it without importing another domain app. Behaviour is unchanged: the existing
knowledge tests stay as the safety net, and `knowledge.internal_auth` stays importable.
"""

import hashlib
import hmac
import time

import pytest
from django.test import override_settings
from rest_framework.response import Response
from rest_framework.test import APIRequestFactory

from core import internal_auth
from core.internal_auth import (
    NONCE_HEADER,
    SIGNATURE_HEADER,
    TIMESTAMP_HEADER,
    InternalAuthError,
    InternalView,
    sign_request,
    verify_internal_request,
)

TOKEN = "shared-internal-token-0123456789"  # noqa: S105 - test fixture
PATH = "/api/v1/integrations/internal/organisations/x/resolve/shop/"


class FakeNonceStore:
    def __init__(self):
        self.seen = set()

    def set(self, key, value, ex=None, nx=False):
        if nx and key in self.seen:
            return None
        self.seen.add(key)
        return True


def _headers(token=TOKEN, method="GET", path=PATH, body=b"", ts=None, nonce="n-1"):
    ts = int(time.time()) if ts is None else ts
    digest = hashlib.sha256(body).hexdigest()
    canonical = f"{method}.{path}.{ts}.{nonce}.{digest}".encode()
    return {
        TIMESTAMP_HEADER: str(ts),
        NONCE_HEADER: nonce,
        SIGNATURE_HEADER: hmac.new(token.encode(), canonical, hashlib.sha256).hexdigest(),
    }


@pytest.fixture
def nonces(monkeypatch):
    store = FakeNonceStore()
    monkeypatch.setattr(internal_auth, "nonce_client", lambda: store)
    return store


@pytest.mark.unit
def test_header_constants_match_the_agent_client():
    assert TIMESTAMP_HEADER == "HTTP_X_SHARPPACE_TIMESTAMP"
    assert NONCE_HEADER == "HTTP_X_SHARPPACE_NONCE"
    assert SIGNATURE_HEADER == "HTTP_X_SHARPPACE_SIGNATURE"


@pytest.mark.unit
def test_sign_request_uses_the_documented_canonical_string():
    ts, nonce, body = 1_700_000_000, "abc", b'{"a":1}'
    expected = hmac.new(
        TOKEN.encode(),
        f"GET.{PATH}.{ts}.{nonce}.{hashlib.sha256(body).hexdigest()}".encode(),
        hashlib.sha256,
    ).hexdigest()
    assert (
        sign_request(token=TOKEN, method="get", path=PATH, timestamp=ts, nonce=nonce, body=body)
        == expected
    )


@pytest.mark.unit
def test_knowledge_module_reuses_the_shared_implementation():
    from knowledge import internal_auth as knowledge_auth

    assert knowledge_auth.sign_request is sign_request
    assert knowledge_auth.InternalAuthError is InternalAuthError
    assert knowledge_auth.TIMESTAMP_HEADER == TIMESTAMP_HEADER


@override_settings(AI_INTERNAL_TOKEN=TOKEN, KNOWLEDGE_INTERNAL_MAX_AGE_SECONDS=300)
@pytest.mark.unit
def test_valid_request_is_accepted_once_and_replay_is_refused(nonces):
    headers = _headers()
    verify_internal_request(method="GET", path=PATH, headers=headers, body=b"")
    with pytest.raises(InternalAuthError):
        verify_internal_request(method="GET", path=PATH, headers=headers, body=b"")


@override_settings(AI_INTERNAL_TOKEN=TOKEN, KNOWLEDGE_INTERNAL_MAX_AGE_SECONDS=300)
@pytest.mark.unit
@pytest.mark.parametrize(
    "case",
    ["wrong_token", "other_path", "other_method", "stale", "future", "no_nonce", "no_signature"],
)
def test_bad_requests_are_refused(nonces, case):
    headers = _headers()
    path, method = PATH, "GET"
    if case == "wrong_token":
        headers = _headers(token="another-token-0123456789-abcdef")  # noqa: S106
    elif case == "other_path":
        path = PATH.replace("shop", "other")
    elif case == "other_method":
        method = "POST"
    elif case == "stale":
        headers = _headers(ts=int(time.time()) - 10_000)
    elif case == "future":
        headers = _headers(ts=int(time.time()) + 600)
    elif case == "no_nonce":
        headers.pop(NONCE_HEADER)
    elif case == "no_signature":
        headers.pop(SIGNATURE_HEADER)
    with pytest.raises(InternalAuthError):
        verify_internal_request(method=method, path=path, headers=headers, body=b"")


@override_settings(AI_INTERNAL_TOKEN="", KNOWLEDGE_INTERNAL_MAX_AGE_SECONDS=300)
@pytest.mark.unit
def test_unset_token_fails_closed(nonces):
    with pytest.raises(InternalAuthError):
        verify_internal_request(method="GET", path=PATH, headers=_headers(), body=b"")


@override_settings(AI_INTERNAL_TOKEN=TOKEN, KNOWLEDGE_INTERNAL_MAX_AGE_SECONDS=300)
@pytest.mark.unit
def test_nonce_store_outage_fails_closed(monkeypatch):
    class Down:
        def set(self, *_a, **_k):
            raise ConnectionError("redis down")

    monkeypatch.setattr(internal_auth, "nonce_client", lambda: Down())
    with pytest.raises(InternalAuthError):
        verify_internal_request(method="GET", path=PATH, headers=_headers(), body=b"")


@override_settings(AI_INTERNAL_TOKEN=TOKEN, KNOWLEDGE_INTERNAL_MAX_AGE_SECONDS=300)
@pytest.mark.unit
def test_internal_view_is_session_less_and_rejects_unsigned_requests(nonces):
    class Probe(InternalView):
        def get(self, request):
            self._verify(request)
            return Response({"ok": 1})

    assert Probe.authentication_classes == []
    response = Probe.as_view()(APIRequestFactory().get(PATH))
    assert response.status_code == 403
