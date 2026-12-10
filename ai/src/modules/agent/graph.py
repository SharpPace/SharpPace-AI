"""Compile the agent graph with a bounded generate/validate loop (Task 6.05)."""

from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from src.modules.agent import consts
from src.modules.agent.nodes import (
    make_decide_escalation,
    make_escalate,
    make_generate,
    make_prepare,
    make_validate,
)
from src.modules.agent.state import GraphState
from src.modules.llm.provider import LLMConfig, LLMProvider


def build_graph(
    *,
    provider: LLMProvider,
    config: LLMConfig,
    max_response_characters: int = 2000,
):
    """Return a compiled graph. The provider is injected (no network at import).

    The per-run attempt cap is read from ``state["max_generation_attempts"]``
    (set by ``initial_state``), so the graph object itself is attempt-agnostic.
    """
    builder = StateGraph(GraphState)
    builder.add_node(consts.PREPARE, make_prepare())
    builder.add_node(consts.GENERATE, make_generate(provider, config))
    builder.add_node(consts.VALIDATE, make_validate(max_response_characters))
    builder.add_node(consts.DECIDE_ESCALATION, make_decide_escalation())
    builder.add_node(consts.ESCALATE, make_escalate())

    builder.add_edge(START, consts.PREPARE)
    builder.add_edge(consts.PREPARE, consts.GENERATE)
    builder.add_edge(consts.GENERATE, consts.VALIDATE)

    def route_after_validate(state: GraphState) -> str:
        if state["error_category"] is not None:
            return "end"
        if state["output_valid"]:
            return "decide"
        if state["generation_attempts"] < state["max_generation_attempts"]:
            return "retry"
        return "escalate"

    builder.add_conditional_edges(
        consts.VALIDATE,
        route_after_validate,
        {
            "retry": consts.GENERATE,
            "decide": consts.DECIDE_ESCALATION,
            "escalate": consts.ESCALATE,
            "end": END,
        },
    )
    builder.add_edge(consts.DECIDE_ESCALATION, END)
    builder.add_edge(consts.ESCALATE, END)

    return builder.compile()
