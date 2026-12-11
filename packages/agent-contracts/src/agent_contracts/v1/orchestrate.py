"""Django to platform-planner contract: OrchestrateRequest and OrchestrateResponse."""

from __future__ import annotations

from typing import Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from agent_contracts.v1.agent import AgentResponse, TaskPayload
from agent_contracts.v1.context import ExecutionContext
from agent_contracts.v1.types import (
    AgentId,
    ContractVersion,
    CorrelationId,
    Message,
    SafeCode,
)

PlanAction = Literal["delegate", "respond", "clarify", "escalate", "refuse"]


class OrchestrateRequest(BaseModel):
    """What Django sends. Identity and permissions live only inside ``context``."""

    model_config = ConfigDict(extra="forbid")

    contract_version: ContractVersion
    correlation_id: CorrelationId
    context: ExecutionContext
    message: Message
    enabled_agent_ids: list[AgentId] = Field(default_factory=list, max_length=10)
    target_agent_id: AgentId | None = None
    task_payload: TaskPayload = None


class OrchestrateResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    contract_version: ContractVersion
    root_execution_id: UUID
    plan_action: PlanAction
    reason_code: SafeCode
    delegated_agent_id: AgentId | None = None
    planner_llm_calls: int = Field(ge=0, strict=True)
    agent_response: AgentResponse

    @model_validator(mode="after")
    def _delegation_consistency(self) -> Self:
        if self.plan_action == "delegate":
            if self.delegated_agent_id != self.agent_response.agent_id:
                raise ValueError("delegated_agent_id must match the agent response")
        elif self.delegated_agent_id is not None:
            raise ValueError("only a delegate plan may name a delegated agent")
        return self
