"""Graph state and its initial value (Task 6.05)."""

from __future__ import annotations

from typing import TypedDict


class TokenUsage(TypedDict):
    input_tokens: int
    output_tokens: int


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


def initial_state(
    *,
    system_prompt: str,
    input_message: str,
    max_generation_attempts: int,
    escalation_enabled: bool = True,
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
    )
