"""Graph node functions (Tasks 6.05/6.06, 7.06/7.08)."""

from __future__ import annotations

import re
from typing import Any, Protocol
from uuid import UUID

from src.modules.agent.consts import CITATION_PATTERN, ESCALATE_PREFIX
from src.modules.agent.state import GraphState
from src.modules.knowledge.retrieval import Retriever, format_sources_block
from src.modules.llm.exceptions import ProviderError
from src.modules.llm.provider import LLMConfig, LLMMessage, LLMProvider


class NodeFn(Protocol):
    """A synchronous graph node: takes the state and returns a partial update."""

    def __call__(self, state: GraphState) -> dict[str, Any]: ...


class AsyncNodeFn(Protocol):
    """An async graph node: awaited by LangGraph under ainvoke."""

    async def __call__(self, state: GraphState) -> dict[str, Any]: ...


def make_prepare() -> NodeFn:
    def prepare(state: GraphState) -> dict:
        return {"node_trace": state["node_trace"] + ["prepare"]}

    return prepare


def make_retrieve(
    retriever: Retriever | None,
    *,
    organisation_id: UUID | None,
    knowledge_base_ids: list[UUID],
    model_key: str,
) -> AsyncNodeFn:
    async def retrieve(state: GraphState) -> dict:
        trace = state["node_trace"] + ["retrieve"]
        if retriever is None or not state["retrieval_enabled"]:
            return {"node_trace": trace, "retrieval_attempted": False}
        try:
            evidence = await retriever.retrieve(
                organisation_id=organisation_id,
                knowledge_base_ids=knowledge_base_ids,
                model_key=model_key,
                query=state["input_message"],
            )
        except Exception:  # provider or store failure: escalate, do not answer
            return {
                "node_trace": trace,
                "retrieval_attempted": True,
                "escalate": True,
                "status": "failed",
                "error_category": "retrieval_error",
                "escalation_reason": "failed",
                "escalation_detail": "Knowledge retrieval failed for this request.",
            }
        return {
            "node_trace": trace,
            "retrieval_attempted": True,
            "evidence": [
                {
                    "label": e.label,
                    "chunk_id": e.chunk_id,
                    "source_id": e.source_id,
                    "location": e.location,
                    "title": e.title,
                }
                for e in evidence
            ],
            "sources_block": format_sources_block(evidence),
        }

    return retrieve


def make_generate(provider: LLMProvider, config: LLMConfig) -> NodeFn:
    def generate(state: GraphState) -> dict:
        trace = state["node_trace"] + ["generate"]
        attempts = state["generation_attempts"] + 1
        system = state["system_prompt"]
        if state["retrieval_enabled"]:
            if state["evidence"]:
                system = (
                    f"{system}\n\nUse only the facts in the SOURCES to answer. "
                    "Cite each "
                    "fact you use with its bracket label, e.g. [S1]. If the SOURCES do "
                    "not contain the answer, do not guess; start your reply with "
                    f"'{ESCALATE_PREFIX}'.\n\nSOURCES:\n{state['sources_block']}"
                )
            else:
                system = (
                    f"{system}\n\nNo business sources were found for this question. "
                    "Do not "
                    f"invent an answer; start your reply with '{ESCALATE_PREFIX}'."
                )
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
        prev = state["token_usage"]
        return {
            "node_trace": trace,
            "generation_attempts": attempts,
            "answer": result.text,
            "validation_feedback": None,
            "token_usage": {
                "input_tokens": prev["input_tokens"] + result.input_tokens,
                "output_tokens": prev["output_tokens"] + result.output_tokens,
            },
        }

    return generate


def _validate_citations(answer: str, evidence: list) -> tuple[list[str], set[str]]:
    """Return (valid labels used, invalid labels used) found in the answer."""
    valid_labels = {e["label"] for e in evidence}
    used = [f"S{n}" for n in re.findall(CITATION_PATTERN, answer)]
    valid_used = [label for label in used if label in valid_labels]
    invalid_used = {label for label in used if label not in valid_labels}
    return valid_used, invalid_used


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
                    "Your previous response was empty. Provide a concise answer or "
                    f"start with '{ESCALATE_PREFIX}'."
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
        if answer.startswith(ESCALATE_PREFIX):
            # Model declined to answer; decide_escalation handles it.
            return {
                "node_trace": trace,
                "output_valid": True,
                "validation_feedback": None,
                "answer_status": "no_source",
            }
        if state["retrieval_enabled"]:
            valid_used, invalid_used = _validate_citations(answer, state["evidence"])
            if invalid_used:
                return {
                    "node_trace": trace,
                    "output_valid": False,
                    "validation_feedback": (
                        "You cited sources that do not exist: "
                        f"{', '.join(sorted(invalid_used))}. Cite only the provided "
                        "source labels, or escalate."
                    ),
                }
            if not state["evidence"]:
                status = "no_source"
            elif valid_used:
                status = "cited"
            else:
                status = "partial"
            return {
                "node_trace": trace,
                "output_valid": True,
                "validation_feedback": None,
                "answer_status": status,
                "citations": sorted(set(valid_used)),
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
