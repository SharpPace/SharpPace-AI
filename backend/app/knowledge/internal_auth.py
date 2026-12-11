"""Signing and verification of the signed internal requests (Option A, Task 7.02b).

Same canonical string as Phase 6 (ai/src/infrastructure/internal_auth.py):
    f"{METHOD}.{path}.{timestamp}.{nonce}.{sha256(body)}"
HMAC-SHA256 with AI_INTERNAL_TOKEN. Verification (AI → Django) uses Redis
SET NX EX for replay protection. Signing (Django → AI) produces the same
signature the AI service verifies.
"""

from __future__ import annotations

import hashlib
import hmac
import time

import redis
from django.conf import settings

TIMESTAMP_HEADER = "HTTP_X_SHARPPACE_TIMESTAMP"
NONCE_HEADER = "HTTP_X_SHARPPACE_NONCE"
SIGNATURE_HEADER = "HTTP_X_SHARPPACE_SIGNATURE"

# Header names as sent on the wire (Django → AI).
OUTBOUND_TIMESTAMP_HEADER = "X-SharpPace-Timestamp"
OUTBOUND_NONCE_HEADER = "X-SharpPace-Nonce"
OUTBOUND_SIGNATURE_HEADER = "X-SharpPace-Signature"


class InternalAuthError(Exception):
    pass


_redis_client: redis.Redis | None = None


def _nonce_client() -> redis.Redis:
    global _redis_client
    if _redis_client is None:
        _redis_client = redis.Redis.from_url(settings.KNOWLEDGE_NONCE_REDIS_URL)
    return _redis_client


def sign_request(
    *, token: str, method: str, path: str, timestamp: int, nonce: str, body: bytes
) -> str:
    """Signature for one internal request. The single Django-side definition of the canonical string."""
    digest = hashlib.sha256(body).hexdigest()
    canonical = f"{method.upper()}.{path}.{timestamp}.{nonce}.{digest}".encode()
    return hmac.new(token.encode(), canonical, hashlib.sha256).hexdigest()


def verify_internal_request(*, method: str, path: str, headers, body: bytes) -> None:
    token = settings.AI_INTERNAL_TOKEN
    if not token:
        raise InternalAuthError("internal token not configured")
    try:
        ts = int(headers.get(TIMESTAMP_HEADER, ""))
    except (TypeError, ValueError) as exc:
        raise InternalAuthError("bad timestamp") from exc
    nonce = headers.get(NONCE_HEADER, "")
    signature = headers.get(SIGNATURE_HEADER, "")
    if not nonce or not signature:
        raise InternalAuthError("missing signature headers")
    now = int(time.time())
    max_age = settings.KNOWLEDGE_INTERNAL_MAX_AGE_SECONDS
    if now - ts > max_age or ts - now > 5:
        raise InternalAuthError("stale request")
    expected = sign_request(
        token=token, method=method, path=path, timestamp=ts, nonce=nonce, body=body
    )
    if not hmac.compare_digest(expected.encode(), signature.strip().lower().encode()):
        raise InternalAuthError("signature mismatch")
    ttl = max_age + 5
    if not _nonce_client().set(f"djnonce:{nonce}", "1", ex=ttl, nx=True):
        raise InternalAuthError("nonce replay")
