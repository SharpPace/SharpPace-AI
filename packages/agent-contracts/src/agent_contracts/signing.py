"""Shared HMAC-SHA256 request signing (byte-compatible with the Phase 6/7 scheme).

Canonical string::

    f"{METHOD}.{path}.{timestamp}.{nonce}.{sha256(body).hexdigest()}"

signed with HMAC-SHA256. ``X-Key-Id`` selects one of at most two active keys so a key
can be rotated without downtime; it is not part of the signed string. Replay protection
lives in ``agent_contracts.replay``.
"""

from __future__ import annotations

import hashlib
import hmac
from collections.abc import Mapping

TIMESTAMP_HEADER = "X-SharpPace-Timestamp"
NONCE_HEADER = "X-SharpPace-Nonce"
SIGNATURE_HEADER = "X-SharpPace-Signature"
KEY_ID_HEADER = "X-Key-Id"

MIN_KEY_BYTES = 32
MAX_ACTIVE_KEYS = 2


class SigningError(Exception):
    """Base class for signing and verification failures."""


class InvalidKeyError(SigningError):
    """A key (or the key set) is missing, too short, or has too many active keys."""


class UnknownKeyError(SigningError):
    """The key id is not one of the active keys."""


class InvalidSignatureError(SigningError):
    """The signature is malformed or does not match the request."""


class ExpiredRequestError(SigningError):
    """The timestamp is outside the freshness window."""


def _check_secret(secret: str) -> bytes:
    raw = secret.encode()
    if len(raw) < MIN_KEY_BYTES:
        raise InvalidKeyError(f"keys must be at least {MIN_KEY_BYTES} bytes")
    return raw


def _canonical(
    *, method: str, path: str, timestamp: int, nonce: str, body: bytes
) -> bytes:
    digest = hashlib.sha256(body).hexdigest()
    return f"{method.upper()}.{path}.{timestamp}.{nonce}.{digest}".encode()


def sign_request(
    *,
    secret: str,
    method: str,
    path: str,
    timestamp: int,
    nonce: str,
    body: bytes,
) -> str:
    """Hex HMAC-SHA256 signature for one request."""
    key = _check_secret(secret)
    canonical = _canonical(
        method=method, path=path, timestamp=timestamp, nonce=nonce, body=body
    )
    return hmac.new(key, canonical, hashlib.sha256).hexdigest()


def verify_request(
    *,
    keys: Mapping[str, str],
    key_id: str,
    method: str,
    path: str,
    timestamp: int,
    nonce: str,
    body: bytes,
    signature: str,
    now: int,
    max_age_seconds: int = 30,
    max_future_skew_seconds: int = 5,
) -> None:
    """Raise a ``SigningError`` unless the request is fresh and correctly signed."""
    if not keys or len(keys) > MAX_ACTIVE_KEYS:
        raise InvalidKeyError(f"1 to {MAX_ACTIVE_KEYS} active keys required")
    for candidate in keys.values():
        _check_secret(candidate)

    # Freshness first: a stale request is rejected before any MAC work.
    if now - timestamp > max_age_seconds or timestamp - now > max_future_skew_seconds:
        raise ExpiredRequestError("request timestamp outside the freshness window")

    secret = keys.get(key_id)
    if secret is None:
        raise UnknownKeyError("unknown key id")

    expected = sign_request(
        secret=secret,
        method=method,
        path=path,
        timestamp=timestamp,
        nonce=nonce,
        body=body,
    )
    # Compare as bytes: hmac.compare_digest raises TypeError on non-ASCII str.
    provided = signature.strip().lower().encode("utf-8")
    if not hmac.compare_digest(expected.encode("ascii"), provided):
        raise InvalidSignatureError("signature mismatch")
