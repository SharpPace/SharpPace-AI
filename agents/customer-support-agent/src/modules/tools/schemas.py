"""Tool definition, call and result types.

``ToolSpec`` is deliberately permissive: the registry is the single place that
enforces the rules, so an invalid spec reaches it and is refused there.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

# read: autonomous when granted. internal_write: bounded internal action scoped to
# organisation + conversation. write: always needs approval. destructive: banned.
RISK_READ = "read"
RISK_INTERNAL_WRITE = "internal_write"
RISK_WRITE = "write"
RISK_DESTRUCTIVE = "destructive"
RISKS = (RISK_READ, RISK_INTERNAL_WRITE, RISK_WRITE, RISK_DESTRUCTIVE)
# Risk tiers the model may be told about.
MODEL_VISIBLE_RISKS = (RISK_READ, RISK_INTERNAL_WRITE)

ErrorCode = Literal[
    "unknown_tool",
    "permission_denied",
    "invalid_input",
    "invalid_output",
    "timeout",
    "provider_error",
    "internal_error",
    "unsafe_operation",
    "approval_required",
    "invalid_context",
    "integration_unavailable",
    "tenant_mismatch",
]

# Fixed model-facing messages: they never carry tool or input content.
ERROR_MESSAGES: dict[str, str] = {
    "unknown_tool": "That tool is not available.",
    "permission_denied": "This tool is not permitted for this request.",
    "invalid_input": "The tool arguments were not valid.",
    "invalid_output": "The tool returned an unusable result.",
    "timeout": "The tool took too long to respond.",
    "provider_error": "The tool could not complete the request.",
    "internal_error": "The tool failed unexpectedly.",
    "unsafe_operation": "This operation is not allowed.",
    "approval_required": "This action needs human approval and was not performed.",
    "invalid_context": "The request context was not valid for this tool.",
    "integration_unavailable": "The required integration is not available.",
    "tenant_mismatch": "The requested resource does not belong to this organisation.",
}

# Codes where the call was refused before or instead of running, as opposed to failing.
DENIED_CODES = frozenset(
    {
        "unknown_tool",
        "permission_denied",
        "unsafe_operation",
        "approval_required",
        "invalid_context",
        "integration_unavailable",
        "tenant_mismatch",
    }
)


class ToolSpec(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", arbitrary_types_allowed=True)

    name: str
    description: str
    input_model: type[BaseModel]
    output_model: type[BaseModel]
    required_capability: str
    risk: str = RISK_READ
    timeout_seconds: float = 5.0
    max_attempts: int = 1
    # Integration (for example a commerce platform) this tool needs, or None.
    integration_type: str | None = None


class ToolCall(BaseModel):
    """What the model proposes. Untrusted: it carries no identity or permission."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=128)
    call_id: str = Field(min_length=1, max_length=128)
    arguments: dict[str, Any] = Field(default_factory=dict)


class ToolCallRecord(BaseModel):
    """Safe audit metadata. Never holds arguments, results or exception messages."""

    model_config = ConfigDict(extra="forbid")

    tool_name: str
    call_id: str
    organisation_id: str
    agent_id: str
    agent_version: int | None = None
    conversation_id: str | None = None
    correlation_id: str
    outcome: Literal["success", "denied", "error"]
    error_code: str | None = None
    exception_type: str | None = None
    risk: str | None = None
    integration_type: str | None = None
    attempts: int = 0
    duration_ms: int = 0
    args_sha256: str | None = None


class ToolResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ok: bool
    call_id: str
    data: dict[str, Any] | None = None
    error_code: ErrorCode | None = None
    error_message: str | None = None
    record: ToolCallRecord
