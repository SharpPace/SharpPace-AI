"""Agent runtime contract v1: AgentRequest, AgentResponse and their parts."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal, Self
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

from agent_contracts.v1.budget import ExecutionBudget
from agent_contracts.v1.context import ExecutionContext
from agent_contracts.v1.types import (
    AgentId,
    ContractVersion,
    CorrelationId,
    Message,
    SafeCode,
    check_payload_size,
)

AnswerStatus = Literal["cited", "partial", "no_source"]
ResponseStatus = Literal[
    "completed", "needs_clarification", "escalated", "refused", "failed", "partial"
]
_ANSWER_STATUSES = frozenset({"completed", "needs_clarification", "refused", "partial"})

TaskPayload = Annotated[dict[str, Any] | None, AfterValidator(check_payload_size)]


class AgentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    contract_version: ContractVersion
    execution_id: UUID
    root_execution_id: UUID
    parent_execution_id: UUID | None = None
    correlation_id: CorrelationId
    agent_id: AgentId
    context: ExecutionContext
    budget: ExecutionBudget
    message: Message
    task_payload: TaskPayload = None


class Citation(BaseModel):
    """Customer-safe source reference. No internal chunk or source ids."""

    model_config = ConfigDict(extra="forbid")

    label: str = Field(pattern=r"^S[1-9][0-9]{0,2}$")
    display_title: str = Field(min_length=1, max_length=200)
    # None for uploaded documents, which have no fetch time.
    fetched_at: datetime | None = None


class SafeExecutionTelemetry(BaseModel):
    """Counts and timings only. Never prompts, answers or secrets."""

    model_config = ConfigDict(extra="forbid")

    input_tokens: int = Field(ge=0, strict=True)
    output_tokens: int = Field(ge=0, strict=True)
    latency_ms: int = Field(ge=0, strict=True)
    llm_calls: int = Field(ge=0, strict=True)
    tool_calls: int = Field(ge=0, strict=True)


class AgentResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    contract_version: ContractVersion
    execution_id: UUID
    agent_id: AgentId
    status: ResponseStatus
    answer: str | None = Field(default=None, max_length=20_000)
    answer_status: AnswerStatus | None = None
    citations: list[Citation] = Field(default_factory=list, max_length=20)
    escalation_required: bool = False
    escalation_reason: SafeCode | None = None
    error_code: SafeCode | None = None
    telemetry: SafeExecutionTelemetry

    @model_validator(mode="after")
    def _status_rules(self) -> Self:
        if self.status in _ANSWER_STATUSES and self.answer is None:
            raise ValueError(f"status {self.status!r} requires an answer")
        if self.status == "escalated" and not (
            self.escalation_required and self.escalation_reason
        ):
            raise ValueError("escalated requires escalation_required and a reason")
        if self.status == "failed" and not self.error_code:
            raise ValueError("failed requires an error_code")
        return self


class ErrorEnvelope(BaseModel):
    """Stable error body for contract-level failures. Fixed code, no exception text."""

    model_config = ConfigDict(extra="forbid")

    contract_version: ContractVersion
    error_code: SafeCode
    message: str = Field(min_length=1, max_length=300)
    correlation_id: CorrelationId
