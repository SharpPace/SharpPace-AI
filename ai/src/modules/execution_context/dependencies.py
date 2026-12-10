"""FastAPI dependency that authenticates and parses the signed request body."""

from __future__ import annotations

import json
import time

from pydantic import ValidationError
from starlette.requests import Request

from src.infrastructure.config import Settings
from src.infrastructure.internal_auth import (
    ExpiredRequestError,
    InvalidSignatureError,
    NonceStore,
    ReplayedNonceError,
    verify_internal_signature,
)
from src.infrastructure.logging import correlation_id_var
from src.modules.common.exceptions import (
    NotAuthenticatedError,
    PayloadTooLargeError,
    PermissionDeniedError,
    ValidationFailedError,
)
from src.modules.execution_context.schemas import ExecuteRequest, ExecutionContext

TIMESTAMP_HEADER = "X-SharpPace-Timestamp"
NONCE_HEADER = "X-SharpPace-Nonce"
SIGNATURE_HEADER = "X-SharpPace-Signature"
REQUIRED_PERMISSION = "agents.execute"


class SignedExecution:
    def __init__(self, context: ExecutionContext, input_message: str) -> None:
        self.context = context
        self.input_message = input_message


async def require_signed_execution(request: Request) -> SignedExecution:
    settings: Settings = request.app.state.settings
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

    try:
        data = json.loads(body or b"{}")
    except json.JSONDecodeError as exc:
        raise ValidationFailedError("request body is not valid JSON") from exc

    try:
        parsed = ExecuteRequest.model_validate(data)
    except ValidationError as exc:
        raise ValidationFailedError("invalid execution request") from exc

    # Django is the authority for permissions; the AI service refuses to run
    # a signed context that does not carry the execution permission (D-6).
    if REQUIRED_PERMISSION not in parsed.context.permission_context.permissions:
        raise PermissionDeniedError("agent execution permission is required")

    # Reconcile request-wide logging correlation_id with the signed context.
    correlation_id_var.set(parsed.context.correlation_id)
    return SignedExecution(context=parsed.context, input_message=parsed.input.message)
