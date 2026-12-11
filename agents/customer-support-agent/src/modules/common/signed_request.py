"""Verify a signed internal request and return its body (shared by signed routes).

Checks the three SharpPace headers, the body size cap, the HMAC signature, the
timestamp window and the nonce. Returns the raw body; each route parses it.
"""

from __future__ import annotations

import time

from starlette.requests import Request

from src.infrastructure.internal_auth import (
    ExpiredRequestError,
    InvalidSignatureError,
    NonceStore,
    ReplayedNonceError,
    verify_internal_signature,
)
from src.modules.common.exceptions import NotAuthenticatedError, PayloadTooLargeError

TIMESTAMP_HEADER = "X-SharpPace-Timestamp"
NONCE_HEADER = "X-SharpPace-Nonce"
SIGNATURE_HEADER = "X-SharpPace-Signature"


async def verify_signed_body(request: Request) -> bytes:
    settings = request.app.state.settings
    nonce_store: NonceStore | None = getattr(request.app.state, "nonce_store", None)

    timestamp_raw = request.headers.get(TIMESTAMP_HEADER)
    nonce = request.headers.get(NONCE_HEADER)
    signature = request.headers.get(SIGNATURE_HEADER)
    if not timestamp_raw or not nonce or not signature:
        raise NotAuthenticatedError("missing internal authentication headers")

    try:
        timestamp = int(timestamp_raw)
    except ValueError as exc:
        raise NotAuthenticatedError("invalid timestamp header") from exc

    body = await request.body()
    if len(body) > settings.max_request_body_bytes:
        raise PayloadTooLargeError("request body exceeds maximum allowed size")

    try:
        verify_internal_signature(
            token=settings.internal_token.get_secret_value(),
            method=request.method,
            path=request.url.path,
            timestamp=timestamp,
            nonce=nonce,
            body=body,
            signature=signature,
            max_age_seconds=settings.context_max_age_seconds,
            max_future_skew_seconds=settings.context_max_future_skew_seconds,
            now=int(time.time()),
            nonce_store=nonce_store,
        )
    except ExpiredRequestError as exc:
        raise NotAuthenticatedError("stale internal request") from exc
    except ReplayedNonceError as exc:
        raise NotAuthenticatedError("replayed internal request") from exc
    except InvalidSignatureError as exc:
        raise NotAuthenticatedError("invalid internal signature") from exc
    return body
