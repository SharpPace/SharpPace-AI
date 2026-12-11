"""Graph state and its initial value (Tasks 6.05, 7.06/7.08)."""

from __future__ import annotations

from typing import Literal, NotRequired, TypedDict

from src.modules.llm.provider import LLMMessage, ToolUse

AnswerStatus = Literal["cited", "partial", "no_source"]


class TokenUsage(TypedDict):
    input_tokens: int
    output_tokens: int


class EvidenceRef(TypedDict):
    label: str
    chunk_id: int
    source_id: str
    location: str
    title: str
    fetched_at: NotRequired[str | None]


class GraphState(TypedDict):
    system_prompt: str
    input_message: str
    answer: str
    escalate: bool
    escalation_reason: str | None
    escalation_detail: str | None
    escalation_enabled: bool
    generation_attempts: int
    max_generation_attempts: int
    output_valid: bool
    validation_feedback: str | None
    node_trace: list[str]
    token_usage: TokenUsage
    status: str
    error_category: str | None
    # Phase 7 (retrieval + grounding)
    retrieval_enabled: bool
    retrieval_attempted: bool
    evidence: list[EvidenceRef]
    sources_block: str
    answer_status: AnswerStatus
    citations: list[str]
    embedding_input_tokens: int
    # Task 8.06 (tool loop)
    pending_tool_uses: list[ToolUse]
    tool_messages: list[LLMMessage]
    tool_calls_made: int
    tool_rounds: int
    # Task 8.12: hard ceiling on model calls for this turn (None = not set).
    llm_calls_made: int
    max_llm_calls: int | None


def initial_state(
    *,
    system_prompt: str,
    input_message: str,
    max_generation_attempts: int,
    escalation_enabled: bool = True,
    retrieval_enabled: bool = False,
    max_llm_calls: int | None = None,
) -> GraphState:
    return GraphState(
        system_prompt=system_prompt,
        input_message=input_message,
        answer="",
        escalate=False,
        escalation_reason=None,
        escalation_detail=None,
        escalation_enabled=escalation_enabled,
        generation_attempts=0,
        max_generation_attempts=max_generation_attempts,
        output_valid=False,
        validation_feedback=None,
        node_trace=[],
        token_usage={"input_tokens": 0, "output_tokens": 0},
        status="",
        error_category=None,
        retrieval_enabled=retrieval_enabled,
        retrieval_attempted=False,
        evidence=[],
        sources_block="",
        answer_status="no_source",
        citations=[],
        embedding_input_tokens=0,
        pending_tool_uses=[],
        tool_messages=[],
        tool_calls_made=0,
        tool_rounds=0,
        llm_calls_made=0,
        max_llm_calls=max_llm_calls,
    )
