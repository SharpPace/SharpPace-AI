"""FastAPI dependency that authenticates and parses the signed request body."""

from __future__ import annotations

import json

from pydantic import ValidationError
from starlette.requests import Request

from src.infrastructure.logging import correlation_id_var
from src.modules.common.exceptions import (
    PermissionDeniedError,
    ValidationFailedError,
)
from src.modules.common.signed_request import (
    NONCE_HEADER,
    SIGNATURE_HEADER,
    TIMESTAMP_HEADER,
    verify_signed_body,
)
from src.modules.execution_context.schemas import ExecuteRequest, ExecutionContext

REQUIRED_PERMISSION = "agents.execute"

__all__ = [
    "NONCE_HEADER",
    "REQUIRED_PERMISSION",
    "SIGNATURE_HEADER",
    "TIMESTAMP_HEADER",
    "SignedExecution",
    "require_signed_execution",
]


class SignedExecution:
    def __init__(self, context: ExecutionContext, input_message: str) -> None:
        self.context = context
        self.input_message = input_message


async def require_signed_execution(request: Request) -> SignedExecution:
    body = await verify_signed_body(request)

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
