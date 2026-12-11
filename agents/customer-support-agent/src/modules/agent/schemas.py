"""Response schemas for the execute endpoint (Tasks 6.06, 7.08)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from src.modules.agent.history import ExecutionRecord

# Pre-aligned with the escalation vocabulary planned for Phase 9 (no Django
# HumanEscalation model exists yet; roadmap 4.11/4.12 deferred to Phase 9).
EscalationReason = Literal[
    "uncertain",
    "sensitive",
    "unauthorised",
    "failed",
    "customer_request",
]


class AgentOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str
    escalate: bool
    escalation_reason: EscalationReason | None = None
    escalation_detail: str | None = None
    # Phase 7: server-validated citation labels and grounding status.
    citations: list[str] = Field(default_factory=list)
    answer_status: Literal["cited", "partial", "no_source"] = "no_source"


class ExecuteResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    execution_id: str
    status: Literal["succeeded", "escalated", "failed"]
    output: AgentOutput
    history: ExecutionRecord
