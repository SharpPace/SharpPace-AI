"""Hop 1: verify the HMAC-signed request from Django and return its raw body.

Every authentication failure returns the same 401 body, so a caller cannot tell a
missing header from a forged signature, an unknown key id, a stale timestamp or a
replayed nonce. An unreachable nonce store fails closed (503).
"""

from __future__ import annotations

import time

from agent_contracts.replay import NonceStore, NonceStoreUnavailableError
from agent_contracts.signing import (
    KEY_ID_HEADER,
    NONCE_HEADER,
    SIGNATURE_HEADER,
    TIMESTAMP_HEADER,
    SigningError,
    verify_request,
)
from starlette.requests import Request

from src.modules.common.exceptions import (
    NotAuthenticatedError,
    PayloadTooLargeError,
    ServiceUnavailableError,
)

AUTH_FAILED = "Authentication failed."


async def verify_hop1(request: Request) -> bytes:
    settings = request.app.state.settings
    nonce_store: NonceStore = request.app.state.nonce_store

    key_id = request.headers.get(KEY_ID_HEADER)
    timestamp_raw = request.headers.get(TIMESTAMP_HEADER)
    nonce = request.headers.get(NONCE_HEADER)
    signature = request.headers.get(SIGNATURE_HEADER)
    if not key_id or not timestamp_raw or not nonce or not signature:
        raise NotAuthenticatedError(AUTH_FAILED)
    try:
        timestamp = int(timestamp_raw)
    except ValueError as exc:
        raise NotAuthenticatedError(AUTH_FAILED) from exc

    declared = request.headers.get("content-length")
    if declared is not None and declared.isdigit():
        if int(declared) > settings.max_request_body_bytes:
            raise PayloadTooLargeError("request body exceeds maximum allowed size")
    body = await request.body()
    if len(body) > settings.max_request_body_bytes:
        raise PayloadTooLargeError("request body exceeds maximum allowed size")

    now = int(time.time())
    try:
        verify_request(
            keys=settings.hop1_secrets(),
            key_id=key_id,
            method=request.method,
            path=request.url.path,
            timestamp=timestamp,
            nonce=nonce,
            body=body,
            signature=signature,
            now=now,
            max_age_seconds=settings.context_max_age_seconds,
            max_future_skew_seconds=settings.context_max_future_skew_seconds,
        )
    except SigningError as exc:
        raise NotAuthenticatedError(AUTH_FAILED) from exc

    ttl = settings.context_max_age_seconds + settings.context_max_future_skew_seconds
    try:
        fresh = nonce_store.check_and_record(
            f"{key_id}:{nonce}", now=now, ttl_seconds=ttl
        )
    except NonceStoreUnavailableError as exc:
        raise ServiceUnavailableError("Service unavailable.") from exc
    if not fresh:
        raise NotAuthenticatedError(AUTH_FAILED)
    return body
