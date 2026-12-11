"""Orchestration plan and the planner seam (deterministic now, LLM-backed later)."""

from __future__ import annotations

from typing import Literal, Protocol, runtime_checkable

from agent_contracts.v1 import OrchestrateRequest
from pydantic import BaseModel, ConfigDict, Field

from src.modules.agent_registry.registry import AgentRegistry

PlanAction = Literal["delegate", "respond", "clarify", "escalate", "refuse"]


class OrchestrationPlan(BaseModel):
    """The planner's proposal. Neither planner is a security authority."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    action: PlanAction
    target_agent_id: str | None = None
    reason_code: str = Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")
    llm_calls: int = Field(default=0, ge=0)


@runtime_checkable
class PlatformPlanner(Protocol):
    """A future ``LLMPlanner`` implements this without changing Django or any agent."""

    def plan(
        self, request: OrchestrateRequest, registry: AgentRegistry
    ) -> OrchestrationPlan: ...
