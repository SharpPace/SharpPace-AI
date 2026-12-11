"""Task 6.02 — internal service authentication (HMAC-signed context).

The AI service trusts a request only when the body is signed with the shared
secret (binding method + path + timestamp + nonce + body) and the request is
fresh (replay window) and not a replayed nonce. These unit tests exercise the
verifier directly; route-level enforcement is covered in the integration tests.
"""

from __future__ import annotations

import hashlib
import hmac
import time

import pytest

from src.infrastructure.internal_auth import (
    ExpiredRequestError,
    InMemoryNonceStore,
    InvalidSignatureError,
    ReplayedNonceError,
    verify_internal_signature,
)

TOKEN = "unit-token-0123456789abcdef0123"  # noqa: S105
METHOD = "POST"
PATH = "/api/v1/agent/execute"


def _sign(
    body: bytes,
    ts: int,
    nonce: str,
    token: str = TOKEN,
    method: str = METHOD,
    path: str = PATH,
) -> str:
    digest = hashlib.sha256(body).hexdigest()
    canonical = f"{method.upper()}.{path}.{ts}.{nonce}.{digest}".encode()
    return hmac.new(token.encode(), canonical, hashlib.sha256).hexdigest()


def _verify(body: bytes, ts: int, nonce: str, sig: str, *, now: int, **over):
    kwargs = dict(
        token=TOKEN,
        method=METHOD,
        path=PATH,
        timestamp=ts,
        nonce=nonce,
        body=body,
        signature=sig,
        max_age_seconds=30,
        now=now,
    )
    kwargs.update(over)
    verify_internal_signature(**kwargs)


@pytest.mark.unit
@pytest.mark.security
def test_valid_signature_passes():
    """A correctly signed, fresh request verifies without raising."""
    body = b'{"hello":"world"}'
    ts = int(time.time())
    _verify(body, ts, "n1", _sign(body, ts, "n1"), now=ts)


@pytest.mark.unit
@pytest.mark.security
def test_tampered_body_is_rejected():
    """Changing the body after signing invalidates the signature."""
    ts = int(time.time())
    sig = _sign(b'{"amount":10}', ts, "n1")
    with pytest.raises(InvalidSignatureError):
        _verify(b'{"amount":1000}', ts, "n1", sig, now=ts)


@pytest.mark.unit
@pytest.mark.security
def test_wrong_method_is_rejected():
    """A signature bound to GET does not authenticate a POST."""
    body = b"{}"
    ts = int(time.time())
    sig = _sign(body, ts, "n1", method="GET")
    with pytest.raises(InvalidSignatureError):
        _verify(body, ts, "n1", sig, now=ts, method="POST")


@pytest.mark.unit
@pytest.mark.security
def test_wrong_path_is_rejected():
    """A signature bound to another path does not authenticate this one."""
    body = b"{}"
    ts = int(time.time())
    sig = _sign(body, ts, "n1", path="/api/v1/other")
    with pytest.raises(InvalidSignatureError):
        _verify(body, ts, "n1", sig, now=ts, path="/api/v1/agent/execute")


@pytest.mark.unit
@pytest.mark.security
def test_wrong_token_is_rejected():
    """A signature made with a different secret is rejected."""
    body = b"{}"
    ts = int(time.time())
    sig = _sign(body, ts, "n1", token="attacker-secret")
    with pytest.raises(InvalidSignatureError):
        _verify(body, ts, "n1", sig, now=ts)


@pytest.mark.unit
@pytest.mark.security
def test_expired_request_is_rejected():
    """A request older than the replay window is rejected (replay defence)."""
    body = b"{}"
    ts = 1_000_000
    sig = _sign(body, ts, "n1")
    with pytest.raises(ExpiredRequestError):
        _verify(body, ts, "n1", sig, now=ts + 31)


@pytest.mark.unit
@pytest.mark.security
def test_future_timestamp_outside_skew_is_rejected():
    """A timestamp beyond the small future-skew bound is rejected."""
    body = b"{}"
    ts = 2_000_000
    sig = _sign(body, ts, "n1")
    with pytest.raises(ExpiredRequestError):
        _verify(body, ts, "n1", sig, now=ts - 60, max_future_skew_seconds=5)


@pytest.mark.unit
@pytest.mark.security
def test_malformed_signature_is_rejected_not_crashed():
    """A non-hex / wrong-length signature is rejected cleanly."""
    body = b"{}"
    ts = int(time.time())
    with pytest.raises(InvalidSignatureError):
        _verify(body, ts, "n1", "not-a-real-signature", now=ts)


@pytest.mark.unit
@pytest.mark.security
def test_replayed_nonce_is_rejected():
    """Re-using a nonce within the window is rejected when a nonce store is set."""
    store = InMemoryNonceStore()
    body = b"{}"
    ts = int(time.time())
    sig = _sign(body, ts, "n1")
    _verify(body, ts, "n1", sig, now=ts, nonce_store=store)  # first use OK
    with pytest.raises(ReplayedNonceError):
        _verify(body, ts, "n1", sig, now=ts, nonce_store=store)  # replay rejected


@pytest.mark.unit
@pytest.mark.security
def test_in_memory_nonce_store_distinguishes_nonces():
    """Distinct nonces are each accepted once."""
    store = InMemoryNonceStore()
    now = int(time.time())
    assert store.check_and_record("a", now=now, ttl_seconds=30) is True
    assert store.check_and_record("b", now=now, ttl_seconds=30) is True
    assert store.check_and_record("a", now=now, ttl_seconds=30) is False


@pytest.mark.unit
@pytest.mark.security
def test_expired_nonce_is_purged_and_can_be_reused():
    """C1: after its TTL a nonce is purged and is accepted again."""
    store = InMemoryNonceStore()
    assert store.check_and_record("x", now=100, ttl_seconds=10) is True
    assert store.check_and_record("x", now=111, ttl_seconds=10) is True


@pytest.mark.unit
@pytest.mark.security
def test_full_store_refuses_new_and_evicted_nonces_fail_closed():
    """C2 (D-12a): at capacity the store refuses rather than evicting a live nonce."""
    store = InMemoryNonceStore(max_entries=2)
    assert store.check_and_record("a", now=100, ttl_seconds=30) is True
    assert store.check_and_record("b", now=100, ttl_seconds=30) is True
    assert store.check_and_record("c", now=100, ttl_seconds=30) is False
    assert store.check_and_record("a", now=100, ttl_seconds=30) is False


@pytest.mark.unit
@pytest.mark.security
def test_non_ascii_signature_is_rejected_not_crashed():
    """N1: non-ASCII signature maps to InvalidSignatureError, not a TypeError (500)."""
    body = b"{}"
    ts = int(time.time())
    with pytest.raises(InvalidSignatureError):
        _verify(body, ts, "n1", "é" * 64, now=ts)


@pytest.mark.unit
@pytest.mark.security
def test_signature_for_other_nonce_is_rejected():
    """N6: a signature made for nonce A does not authenticate nonce B."""
    body = b"{}"
    ts = int(time.time())
    sig = _sign(body, ts, "nonce-A")
    with pytest.raises(InvalidSignatureError):
        _verify(body, ts, "nonce-B", sig, now=ts)


@pytest.mark.unit
@pytest.mark.security
def test_signature_for_other_timestamp_is_rejected():
    """N7: a signature made for timestamp T does not authenticate T+1."""
    body = b"{}"
    ts = int(time.time())
    sig = _sign(body, ts, "n1")
    with pytest.raises(InvalidSignatureError):
        _verify(body, ts + 1, "n1", sig, now=ts + 1)


@pytest.mark.unit
@pytest.mark.security
def test_request_exactly_at_max_age_is_accepted():
    """N8: the freshness window is inclusive at max_age_seconds (boundary)."""
    body = b"{}"
    ts = 1_000_000
    sig = _sign(body, ts, "n1")
    _verify(body, ts, "n1", sig, now=ts + 30)


@pytest.mark.unit
@pytest.mark.security
def test_invalid_signature_does_not_consume_nonce():
    """N9: a request failing the signature check must not burn its nonce."""
    store = InMemoryNonceStore()
    body = b"{}"
    ts = int(time.time())
    with pytest.raises(InvalidSignatureError):
        _verify(body, ts, "n-shared", "0" * 64, now=ts, nonce_store=store)
    _verify(
        body, ts, "n-shared", _sign(body, ts, "n-shared"), now=ts, nonce_store=store
    )
