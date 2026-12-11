"""Orchestration: plan, attenuate, delegate, guard, log (Task 8.02).

Failures are returned as a normal response with ``status`` ``failed`` and an escalation
flag (the Phase 6 rule), never as an HTTP error, so Django always gets a response it can
hand to a human.
"""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import Callable

from agent_contracts.v1 import (
    CONTRACT_VERSION,
    AgentRequest,
    AgentResponse,
    OrchestrateRequest,
    OrchestrateResponse,
    SafeExecutionTelemetry,
)

from src.infrastructure.config import Settings
from src.infrastructure.logging import log_event
from src.modules.agent_registry.registry import (
    PLANNER_AGENT_ID,
    AgentEntry,
    AgentRegistry,
)
from src.modules.orchestration.attenuation import attenuate_capabilities
from src.modules.orchestration.budget import delegated, new_budget
from src.modules.orchestration.invoker import AgentInvocationError, AgentInvoker
from src.modules.planner.schemas import OrchestrationPlan, PlatformPlanner
from src.modules.response_guard.guard import apply_platform_guard

logger = logging.getLogger("planner.orchestration")

REFUSAL_MESSAGE = (
    "I'm not able to help with that right now, so I'm passing you to a human colleague."
)
_ZERO = {"input_tokens": 0, "output_tokens": 0, "llm_calls": 0, "tool_calls": 0}


def _telemetry(latency_ms: int) -> SafeExecutionTelemetry:
    return SafeExecutionTelemetry(latency_ms=latency_ms, **_ZERO)


def _refused(root_id: uuid.UUID, reason: str, latency_ms: int) -> AgentResponse:
    return AgentResponse(
        contract_version=CONTRACT_VERSION,
        execution_id=root_id,
        agent_id=PLANNER_AGENT_ID,
        status="refused",
        answer=REFUSAL_MESSAGE,
        answer_status="no_source",
        escalation_required=True,
        escalation_reason=reason,
        error_code=reason,
        telemetry=_telemetry(latency_ms),
    )


def _failed(
    entry: AgentEntry, execution_id: uuid.UUID, code: str, latency_ms: int
) -> AgentResponse:
    return AgentResponse(
        contract_version=CONTRACT_VERSION,
        execution_id=execution_id,
        agent_id=entry.agent_id,
        status="failed",
        escalation_required=True,
        escalation_reason="failed",
        error_code=code,
        telemetry=_telemetry(latency_ms),
    )


async def orchestrate(
    request: OrchestrateRequest,
    *,
    settings: Settings,
    registry: AgentRegistry,
    planner: PlatformPlanner,
    invoker: AgentInvoker,
    clock_ms: Callable[[], int] = lambda: int(time.time() * 1000),
) -> OrchestrateResponse:
    started = time.perf_counter()
    root_id = uuid.uuid4()

    def elapsed_ms() -> int:
        return int((time.perf_counter() - started) * 1000)

    plan: OrchestrationPlan = planner.plan(request, registry)
    budget = new_budget(settings, now_ms=clock_ms())
    action, reason, delegated_id = plan.action, plan.reason_code, None
    entry = registry.available(plan.target_agent_id) if plan.target_agent_id else None

    if plan.action == "delegate" and budget.max_delegation_depth < 1:
        action, reason, entry = "refuse", "delegation_depth_exceeded", None

    if action == "delegate" and entry is not None:
        delegated_id = entry.agent_id
        agent_request = AgentRequest(
            contract_version=CONTRACT_VERSION,
            execution_id=uuid.uuid4(),
            root_execution_id=root_id,
            parent_execution_id=None,
            correlation_id=request.correlation_id,
            agent_id=entry.agent_id,
            context=request.context.model_copy(
                update={
                    "allowed_capabilities": attenuate_capabilities(
                        request.context.allowed_capabilities,
                        entry,
                        effective=registry.effective_capabilities(entry.agent_id),
                    )
                }
            ),
            budget=delegated(budget),
            message=request.message,
            task_payload=request.task_payload,
        )
        try:
            result = await invoker.invoke(entry, agent_request)
            registry.record_outcome(entry.agent_id, None)
        except AgentInvocationError as exc:
            registry.record_outcome(entry.agent_id, exc.code)
            result = _failed(entry, agent_request.execution_id, exc.code, elapsed_ms())
        except Exception as exc:  # opaque: only the class name is logged
            logger.error(
                "delegation_failed",
                extra={"extra_fields": {"type": type(exc).__name__}},
            )
            registry.record_outcome(entry.agent_id, "internal_error")
            result = _failed(
                entry, agent_request.execution_id, "internal_error", elapsed_ms()
            )
        agent_response = apply_platform_guard(
            result,
            max_response_characters=request.context.agent_config.max_response_characters,
        )
    else:
        action = "refuse"
        agent_response = _refused(root_id, reason, elapsed_ms())

    response = OrchestrateResponse(
        contract_version=CONTRACT_VERSION,
        root_execution_id=root_id,
        plan_action=action,
        reason_code=reason,
        delegated_agent_id=delegated_id,
        planner_llm_calls=plan.llm_calls,
        agent_response=agent_response,
    )
    log_event(
        logger,
        "orchestration",
        root_execution_id=str(root_id),
        organisation_id=str(request.context.organisation_id),
        correlation_id=request.correlation_id,
        plan_action=action,
        reason_code=reason,
        delegated_agent_id=delegated_id,
        status=agent_response.status,
        error_code=agent_response.error_code,
        planner_llm_calls=plan.llm_calls,
        duration_ms=elapsed_ms(),
    )
    return response
