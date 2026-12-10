"""Verification of the HMAC-signed internal request from Django (Task 6.02).

Canonical string::

    f"{method.upper()}.{path}.{timestamp}.{nonce}.{sha256(body).hexdigest()}"

signed with HMAC-SHA256 using ``AI_INTERNAL_TOKEN``.
"""

from __future__ import annotations

import hashlib
import hmac
import threading
from typing import Protocol


class InternalAuthError(Exception):
    """Base class for internal-auth failures."""


class InvalidSignatureError(InternalAuthError):
    """The signature is missing, malformed, or does not match the request."""


class ExpiredRequestError(InternalAuthError):
    """The request timestamp is outside the allowed freshness window."""


class ReplayedNonceError(InternalAuthError):
    """The request nonce has already been used within the freshness window."""


class NonceStore(Protocol):
    """Single-use nonce store (in-memory for dev/single-worker; Redis in prod)."""

    def check_and_record(self, nonce: str, *, now: int, ttl_seconds: int) -> bool:
        """Return True if nonce is fresh and recorded; False if already seen or full."""
        ...


class InMemoryNonceStore:
    """Bounded thread-safe in-memory nonce store with lazy TTL eviction.

    When full (after purging expired entries) the store refuses new nonces rather
    than evicting a live one, so an evicted nonce can never be replayed (D-12a).
    """

    def __init__(self, max_entries: int = 10_000) -> None:
        self._lock = threading.Lock()
        self._entries: dict[str, int] = {}
        self._max_entries = max_entries

    def check_and_record(self, nonce: str, *, now: int, ttl_seconds: int) -> bool:
        with self._lock:
            expired = [k for k, exp in self._entries.items() if exp <= now]
            for k in expired:
                del self._entries[k]
            if nonce in self._entries:
                return False
            if len(self._entries) >= self._max_entries:
                # Fail closed: a full store must not forget a live nonce.
                return False
            self._entries[nonce] = now + ttl_seconds
            return True


def _canonical(
    *, method: str, path: str, timestamp: int, nonce: str, body: bytes
) -> bytes:
    digest = hashlib.sha256(body).hexdigest()
    return f"{method.upper()}.{path}.{timestamp}.{nonce}.{digest}".encode()


def verify_internal_signature(
    *,
    token: str,
    method: str,
    path: str,
    timestamp: int,
    nonce: str,
    body: bytes,
    signature: str,
    max_age_seconds: int,
    max_future_skew_seconds: int = 5,
    now: int,
    nonce_store: NonceStore | None = None,
) -> None:
    """Raise if the request is stale, replayed, or has an invalid signature."""
    if now - timestamp > max_age_seconds or timestamp - now > max_future_skew_seconds:
        raise ExpiredRequestError("request timestamp outside the freshness window")

    expected = hmac.new(
        token.encode(),
        _canonical(
            method=method, path=path, timestamp=timestamp, nonce=nonce, body=body
        ),
        hashlib.sha256,
    ).hexdigest()
    # Compare as bytes: hmac.compare_digest raises TypeError on non-ASCII str.
    provided = signature.strip().lower().encode("utf-8")
    if not hmac.compare_digest(expected.encode("ascii"), provided):
        raise InvalidSignatureError("internal request signature mismatch")

    if nonce_store is not None:
        ttl = max_age_seconds + max_future_skew_seconds
        if not nonce_store.check_and_record(nonce, now=now, ttl_seconds=ttl):
            raise ReplayedNonceError(
                "internal request nonce already used or store full"
            )
