"""Shared constrained types for contract v1."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import AfterValidator, Field, StringConstraints

CONTRACT_VERSION = "1.0"
ContractVersion = Literal["1.0"]

MAX_MESSAGE_CHARACTERS = 10_000
MAX_TASK_PAYLOAD_BYTES = 16_384

# Lowercase kebab-case, 3-64 chars, starting with a letter.
AgentId = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9-]{2,63}$")]
# Dotted lowercase capability key, e.g. ``knowledge.view``, ``tools.get_order_status``.
Capability = Annotated[
    str,
    StringConstraints(pattern=r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$", max_length=64),
]
# A fixed safe token for error codes, reasons and reason codes. Never exception text.
SafeCode = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,63}$")]
CorrelationId = Annotated[str, Field(min_length=1, max_length=128)]


def _non_blank(value: str) -> str:
    if not value.strip():
        raise ValueError("message must not be blank")
    return value


Message = Annotated[
    str,
    Field(min_length=1, max_length=MAX_MESSAGE_CHARACTERS),
    AfterValidator(_non_blank),
]


def check_payload_size(value: dict[str, Any] | None) -> dict[str, Any] | None:
    """Bound ``task_payload`` by its serialised size."""
    if value is None:
        return None
    import json

    if len(json.dumps(value, default=str).encode()) > MAX_TASK_PAYLOAD_BYTES:
        raise ValueError("task_payload is too large")
    return value
