"""Compile the agent graph with retrieval and a bounded generate/validate loop
(Tasks 6.05, 7.06/7.08)."""

from __future__ import annotations

from uuid import UUID

from langgraph.graph import END, START, StateGraph

from src.modules.agent import consts
from src.modules.agent.nodes import (
    make_decide_escalation,
    make_escalate,
    make_generate,
    make_prepare,
    make_retrieve,
    make_validate,
)
from src.modules.agent.state import GraphState
from src.modules.knowledge.retrieval import Retriever
from src.modules.llm.provider import LLMConfig, LLMProvider


def build_graph(
    *,
    provider: LLMProvider,
    config: LLMConfig,
    retriever: Retriever | None = None,
    organisation_id: UUID | None = None,
    knowledge_base_ids: list[UUID] | None = None,
    model_key: str = "",
    max_response_characters: int = 2000,
):
    builder = StateGraph(GraphState)
    builder.add_node(consts.PREPARE, make_prepare())
    builder.add_node(
        consts.RETRIEVE,
        make_retrieve(
            retriever,
            organisation_id=organisation_id,
            knowledge_base_ids=knowledge_base_ids or [],
            model_key=model_key,
        ),
    )
    builder.add_node(consts.GENERATE, make_generate(provider, config))
    builder.add_node(consts.VALIDATE, make_validate(max_response_characters))
    builder.add_node(consts.DECIDE_ESCALATION, make_decide_escalation())
    builder.add_node(consts.ESCALATE, make_escalate())

    builder.add_edge(START, consts.PREPARE)
    builder.add_edge(consts.PREPARE, consts.RETRIEVE)

    def route_after_retrieve(state: GraphState) -> str:
        # A retrieval error sets error_category and escalate; end via escalate.
        return "escalate" if state["error_category"] is not None else "generate"

    builder.add_conditional_edges(
        consts.RETRIEVE,
        route_after_retrieve,
        {"generate": consts.GENERATE, "escalate": consts.ESCALATE},
    )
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
