"""Graph node functions (Tasks 6.05/6.06)."""

from __future__ import annotations

from typing import Any, Protocol

from src.modules.agent.consts import ESCALATE_PREFIX
from src.modules.agent.state import GraphState
from src.modules.llm.exceptions import ProviderError
from src.modules.llm.provider import LLMConfig, LLMMessage, LLMProvider


class NodeFn(Protocol):
    """A graph node: takes the state and returns a partial state update."""

    def __call__(self, state: GraphState) -> dict[str, Any]: ...


def make_prepare() -> NodeFn:
    def prepare(state: GraphState) -> dict:
        return {"node_trace": state["node_trace"] + ["prepare"]}

    return prepare


def make_generate(provider: LLMProvider, config: LLMConfig) -> NodeFn:
    def generate(state: GraphState) -> dict:
        trace = state["node_trace"] + ["generate"]
        attempts = state["generation_attempts"] + 1
        system = state["system_prompt"]
        if state["validation_feedback"]:
            system = (
                f"{system}\n\nPrevious attempt issue: {state['validation_feedback']}"
            )
        try:
            result = provider.generate(
                system=system,
                messages=[LLMMessage(role="user", content=state["input_message"])],
                config=config,
            )
        except ProviderError as exc:
            return {
                "node_trace": trace,
                "generation_attempts": attempts,
                "escalate": True,
                "status": "failed",
                "error_category": exc.category,
                "escalation_reason": "failed",
                "escalation_detail": "The AI provider could not complete the request.",
            }
        prev_usage = state["token_usage"]
        return {
            "node_trace": trace,
            "generation_attempts": attempts,
            "answer": result.text,
            "validation_feedback": None,
            "token_usage": {
                "input_tokens": prev_usage["input_tokens"] + result.input_tokens,
                "output_tokens": prev_usage["output_tokens"] + result.output_tokens,
            },
        }

    return generate


def make_validate(max_response_characters: int) -> NodeFn:
    def validate(state: GraphState) -> dict:
        trace = state["node_trace"] + ["validate"]
        if state["error_category"] is not None:
            return {"node_trace": trace, "output_valid": False}
        answer = state["answer"].strip()
        if not answer:
            return {
                "node_trace": trace,
                "output_valid": False,
                "validation_feedback": (
                    "Your previous response was empty. "
                    "Provide a concise answer or start with ESCALATE:."
                ),
            }
        if len(answer) > max_response_characters:
            return {
                "node_trace": trace,
                "output_valid": False,
                "validation_feedback": (
                    f"Keep your response under {max_response_characters} characters."
                ),
            }
        return {"node_trace": trace, "output_valid": True, "validation_feedback": None}

    return validate


def make_escalate() -> NodeFn:
    def escalate(state: GraphState) -> dict:
        return {
            "node_trace": state["node_trace"] + ["escalate"],
            "escalate": True,
            "status": "escalated",
            "escalation_reason": state["escalation_reason"] or "uncertain",
            "escalation_detail": state["escalation_detail"]
            or "The agent could not produce a valid answer within the attempt limit.",
        }

    return escalate


def make_decide_escalation() -> NodeFn:
    def decide_escalation(state: GraphState) -> dict:
        trace = state["node_trace"] + ["decide_escalation"]
        answer = state["answer"].strip()
        if answer.startswith(ESCALATE_PREFIX):
            detail = (
                answer[len(ESCALATE_PREFIX) :].strip()
                or "Model requested human handoff."
            )
            if state["escalation_enabled"]:
                return {
                    "node_trace": trace,
                    "status": "escalated",
                    "escalate": True,
                    "escalation_reason": "uncertain",
                    "escalation_detail": detail,
                }
            # Escalation disabled: strip the control token so it never reaches
            # the customer; return the remaining text as a normal answer.
            return {
                "node_trace": trace,
                "status": "succeeded",
                "escalate": False,
                "answer": detail,
                "escalation_reason": None,
                "escalation_detail": None,
            }
        return {
            "node_trace": trace,
            "status": "succeeded",
            "escalate": False,
            "escalation_reason": None,
            "escalation_detail": None,
        }

    return decide_escalation
