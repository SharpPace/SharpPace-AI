"""Signed internal requests between the AI services and Django (Tasks 7.02b, 8.09).

One definition of the canonical string, shared by every app that serves internal routes:
    f"{METHOD}.{path}.{timestamp}.{nonce}.{sha256(body)}"
HMAC-SHA256 with AI_INTERNAL_TOKEN. Verification (agent -> Django) refuses stale, future,
tampered and replayed requests, and fails closed when the token is unset or the nonce
store is unavailable. The query string is not signed, so internal routes take no query
parameters.
"""

import hashlib
import hmac
import time

import redis
from django.conf import settings
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.permissions import AllowAny
from rest_framework.views import APIView

TIMESTAMP_HEADER = "HTTP_X_SHARPPACE_TIMESTAMP"
NONCE_HEADER = "HTTP_X_SHARPPACE_NONCE"
SIGNATURE_HEADER = "HTTP_X_SHARPPACE_SIGNATURE"

# Header names as sent on the wire (Django -> AI).
OUTBOUND_TIMESTAMP_HEADER = "X-SharpPace-Timestamp"
OUTBOUND_NONCE_HEADER = "X-SharpPace-Nonce"
OUTBOUND_SIGNATURE_HEADER = "X-SharpPace-Signature"

_FUTURE_SKEW_SECONDS = 5


class InternalAuthError(Exception):
    pass


_redis_client = None


def nonce_client():
    global _redis_client
    if _redis_client is None:
        _redis_client = redis.Redis.from_url(settings.KNOWLEDGE_NONCE_REDIS_URL)
    return _redis_client


def sign_request(*, token, method, path, timestamp, nonce, body):
    """Signature for one internal request: the single Django-side canonical string."""
    digest = hashlib.sha256(body).hexdigest()
    canonical = f"{method.upper()}.{path}.{timestamp}.{nonce}.{digest}".encode()
    return hmac.new(token.encode(), canonical, hashlib.sha256).hexdigest()


def verify_internal_request(*, method, path, headers, body, store=None):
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
    if now - ts > max_age or ts - now > _FUTURE_SKEW_SECONDS:
        raise InternalAuthError("stale request")
    expected = sign_request(
        token=token, method=method, path=path, timestamp=ts, nonce=nonce, body=body
    )
    if not hmac.compare_digest(expected.encode(), signature.strip().lower().encode()):
        raise InternalAuthError("signature mismatch")
    try:
        first_use = (store or nonce_client()).set(f"djnonce:{nonce}", "1", ex=max_age + 5, nx=True)
    except Exception as exc:  # noqa: BLE001 - any store failure must fail closed
        raise InternalAuthError("nonce store unavailable") from exc
    if not first_use:
        raise InternalAuthError("nonce replay")


class InternalView(APIView):
    """Base for signed, session-less internal endpoints. Verifies before any DB read."""

    authentication_classes = []
    permission_classes = [AllowAny]
    verify_function = staticmethod(verify_internal_request)

    def _verify(self, request):
        try:
            self.verify_function(
                method=request.method,
                path=request.path,
                headers=request.META,
                body=request.body,
            )
        except InternalAuthError as exc:
            raise AuthenticationFailed("invalid internal signature") from exc
