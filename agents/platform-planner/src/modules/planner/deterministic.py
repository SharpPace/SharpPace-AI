"""MVP planner: rule-based, no LLM, no I/O.

Routing depends only on Django-signed fields (``enabled_agent_ids``,
``target_agent_id``) and the deployment registry. The customer message and
``task_payload`` are untrusted and are never read here.
"""

from __future__ import annotations

from agent_contracts.v1 import OrchestrateRequest

from src.modules.agent_registry.registry import AgentRegistry
from src.modules.planner.schemas import OrchestrationPlan


def _refuse(reason: str) -> OrchestrationPlan:
    return OrchestrationPlan(action="refuse", reason_code=reason)


def _delegate(agent_id: str, reason: str) -> OrchestrationPlan:
    return OrchestrationPlan(
        action="delegate", target_agent_id=agent_id, reason_code=reason
    )


class DeterministicPlanner:
    def plan(
        self, request: OrchestrateRequest, registry: AgentRegistry
    ) -> OrchestrationPlan:
        entitled = list(dict.fromkeys(request.enabled_agent_ids))
        if not entitled:
            return _refuse("no_agent_enabled")

        target = request.target_agent_id
        if target is not None:
            if target not in entitled:
                return _refuse("agent_not_entitled")
            if registry.available(target) is None:
                return _refuse("agent_unavailable")
            return _delegate(target, "target_bound")

        candidates = [a for a in entitled if registry.available(a) is not None]
        if not candidates:
            return _refuse("agent_unavailable")
        if len(candidates) > 1:
            return _refuse("routing_ambiguous")
        return _delegate(candidates[0], "single_agent")
