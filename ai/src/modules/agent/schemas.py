"""Response schemas for the execute endpoint (Task 6.06)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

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


class ExecuteResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    execution_id: str
    status: Literal["succeeded", "escalated", "failed"]
    output: AgentOutput
    history: ExecutionRecord
