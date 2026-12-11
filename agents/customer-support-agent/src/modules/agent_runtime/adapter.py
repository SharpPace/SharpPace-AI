"""Map the contract-v1 ``AgentRequest`` onto the existing graph and back (Task 8.04).

The agent's graph is unchanged: this module validates the planner's request, builds
the trusted ``ExecutionContext`` from the *signed* context only, runs one turn and
translates the result to an ``AgentResponse``. ``message`` is the only untrusted text
and is passed solely as the user turn; ``task_payload`` is never read.
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime

from agent_contracts.v1 import (
    CONTRACT_VERSION,
    AgentRequest,
    AgentResponse,
    Citation,
    SafeExecutionTelemetry,
)

from src.infrastructure.config import Settings
from src.modules.agent.service import run_agent_turn
from src.modules.agent.state import EvidenceRef
from src.modules.agent_runtime.descriptor import AGENT_ID, EXECUTE_CAPABILITY
from src.modules.execution_context.schemas import AgentConfig, ExecutionContext
from src.modules.knowledge.retrieval import Retriever
from src.modules.llm.provider import LLMProvider
from src.modules.tools.approval import ApprovalSink
from src.modules.tools.gateway import ToolGateway
from src.modules.tools.runtime import ToolBudget

logger = logging.getLogger("ai.agent_runtime")

# This service has one agent identity; the contract context carries no per-organisation
# agent row id, so execution records use a stable id derived from the agent name.
_AGENT_UUID = uuid.uuid5(uuid.NAMESPACE_URL, f"sharppace:agent:{AGENT_ID}")
_REFUSAL = "I'm not able to help with that, so I'm passing you to a human colleague."
_ZERO = {"input_tokens": 0, "output_tokens": 0, "llm_calls": 0, "tool_calls": 0}
_MAX_TITLE = 200


def _failed(request: AgentRequest, code: str) -> AgentResponse:
    return AgentResponse(
        contract_version=CONTRACT_VERSION,
        execution_id=request.execution_id,
        agent_id=AGENT_ID,
        status="failed",
        escalation_required=True,
        escalation_reason="failed",
        error_code=code,
        telemetry=SafeExecutionTelemetry(latency_ms=0, **_ZERO),
    )


def _refused(request: AgentRequest) -> AgentResponse:
    return AgentResponse(
        contract_version=CONTRACT_VERSION,
        execution_id=request.execution_id,
        agent_id=AGENT_ID,
        status="refused",
        answer=_REFUSAL,
        answer_status="no_source",
        escalation_required=True,
        escalation_reason="unauthorised",
        error_code="permission_denied",
        telemetry=SafeExecutionTelemetry(latency_ms=0, **_ZERO),
    )


def _safe_code(value: str | None, default: str) -> str:
    cleaned = "".join(c if c.isalnum() else "_" for c in (value or "").lower())
    cleaned = cleaned.strip("_")
    if not cleaned or not cleaned[0].isalpha():
        return default
    return cleaned[:64]


def _parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def _citations(labels: list[str], evidence: list[EvidenceRef]) -> list[Citation]:
    by_label = {item["label"]: item for item in evidence}
    citations: list[Citation] = []
    for label in labels:
        item = by_label.get(label)
        if item is None:
            continue
        title = item.get("title") or item.get("location") or f"Source {label}"
        citations.append(
            Citation(
                label=label,
                display_title=title[:_MAX_TITLE],
                fetched_at=_parse_time(item.get("fetched_at")),
            )
        )
    return citations


def _context(request: AgentRequest) -> ExecutionContext:
    ctx = request.context
    return ExecutionContext(
        organisation_id=ctx.organisation_id,
        user_id=ctx.user_id,
        agent_id=_AGENT_UUID,
        agent_version=ctx.agent_version,
        conversation_id=ctx.conversation_id,
        allowed_capabilities=list(ctx.allowed_capabilities),
        correlation_id=request.correlation_id,
        agent_config=AgentConfig(
            instructions=ctx.agent_config.instructions,
            escalation_enabled=ctx.agent_config.escalation_enabled,
            max_response_characters=ctx.agent_config.max_response_characters,
            knowledge_base_ids=list(ctx.knowledge_base_ids),
            embedding_model_key=ctx.embedding_model_key,
        ),
    )


async def invoke_agent(
    request: AgentRequest,
    *,
    provider: LLMProvider,
    settings: Settings,
    retriever: Retriever | None,
    now_ms: int,
    tool_gateway: ToolGateway | None = None,
    approval_sink: ApprovalSink | None = None,
) -> AgentResponse:
    if EXECUTE_CAPABILITY not in request.context.allowed_capabilities:
        return _refused(request)
    if request.budget.deadline_epoch_ms <= now_ms:
        return _failed(request, "deadline_exceeded")
    if request.budget.remaining_llm_calls < 1:
        return _failed(request, "budget_exhausted")

    # The planner's LLM-call budget caps the graph's retry attempts.
    bounded = settings.model_copy(
        update={
            "graph_max_generation_attempts": min(
                settings.graph_max_generation_attempts,
                request.budget.remaining_llm_calls,
            )
        }
    )
    try:
        result, evidence = await run_agent_turn(
            context=_context(request),
            input_message=request.message,
            provider=provider,
            settings=bounded,
            retriever=retriever,
            tool_gateway=tool_gateway,
            approval_sink=approval_sink,
            max_llm_calls=request.budget.remaining_llm_calls,
            tool_budget=ToolBudget(
                max_calls=request.budget.remaining_tool_calls,
                max_rounds=request.budget.max_tool_rounds,
                deadline_seconds=(request.budget.deadline_epoch_ms - now_ms) / 1000,
            ),
        )
    except Exception as exc:  # opaque: only the class name is logged
        logger.error(
            "invoke_failed", extra={"extra_fields": {"type": type(exc).__name__}}
        )
        return _failed(request, "internal_error")

    record, output = result.history, result.output
    telemetry = SafeExecutionTelemetry(
        input_tokens=record.input_tokens,
        output_tokens=record.output_tokens,
        latency_ms=record.duration_ms,
        llm_calls=record.node_trace.count("generate"),
        tool_calls=record.tool_calls,
    )
    common = {
        "contract_version": CONTRACT_VERSION,
        "execution_id": request.execution_id,
        "agent_id": AGENT_ID,
        "telemetry": telemetry,
    }
    if result.status == "failed":
        return AgentResponse(
            status="failed",
            escalation_required=True,
            escalation_reason="failed",
            error_code=_safe_code(record.error_category, "execution_failed"),
            **common,
        )
    if result.status == "escalated":
        return AgentResponse(
            status="escalated",
            answer=output.message,
            answer_status=output.answer_status,
            escalation_required=True,
            escalation_reason=_safe_code(output.escalation_reason, "uncertain"),
            **common,
        )
    return AgentResponse(
        status="completed",
        answer=output.message,
        answer_status=output.answer_status,
        citations=_citations(output.citations, evidence),
        **common,
    )
