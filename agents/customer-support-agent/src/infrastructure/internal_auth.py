"""Verification of the HMAC-signed internal request from Django (Task 6.02).

Canonical string::

    f"{method.upper()}.{path}.{timestamp}.{nonce}.{sha256(body).hexdigest()}"

signed with HMAC-SHA256 using ``AI_INTERNAL_TOKEN``.
"""

from __future__ import annotations

import hashlib
import hmac

from agent_contracts.replay import InMemoryNonceStore, NonceStore

__all__ = [
    "ExpiredRequestError",
    "InMemoryNonceStore",
    "InternalAuthError",
    "InvalidSignatureError",
    "NonceStore",
    "ReplayedNonceError",
    "verify_internal_signature",
]


class InternalAuthError(Exception):
    """Base class for internal-auth failures."""


class InvalidSignatureError(InternalAuthError):
    """The signature is missing, malformed, or does not match the request."""


class ExpiredRequestError(InternalAuthError):
    """The request timestamp is outside the allowed freshness window."""


class ReplayedNonceError(InternalAuthError):
    """The request nonce has already been used within the freshness window."""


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
