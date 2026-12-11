"""Hop 2: verify the HMAC-signed request from the platform planner (Task 8.04).

Separate from the Django hop (``AI_INTERNAL_TOKEN``): different secrets, a key-id
selector for rotation, and a separate nonce namespace. Every authentication failure,
including an unconfigured key set, returns the same 401 body. An unreachable nonce store
fails closed (503).
"""

from __future__ import annotations

import time

from agent_contracts.replay import NonceStoreUnavailableError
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
    DomainError,
    NotAuthenticatedError,
    PayloadTooLargeError,
)

AUTH_FAILED = "Authentication failed."
NONCE_NAMESPACE = "hop2"


class ServiceUnavailableError(DomainError):
    status_code = 503
    code = "service_unavailable"


async def verify_hop2(request: Request) -> bytes:
    settings = request.app.state.settings
    nonce_store = request.app.state.nonce_store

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
            keys=settings.hop2_secrets(),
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
            f"{NONCE_NAMESPACE}:{key_id}:{nonce}", now=now, ttl_seconds=ttl
        )
    except NonceStoreUnavailableError as exc:
        raise ServiceUnavailableError("Service unavailable.") from exc
    if not fresh:
        raise NotAuthenticatedError(AUTH_FAILED)
    return body
