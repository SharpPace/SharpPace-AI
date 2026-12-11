"""Tasks 6.05 & 7.06/7.08 — LangGraph flow: state, nodes, retrieval, grounding.

The graph is built with an injected provider (and an injected retriever where
relevant) so it runs with no network or database. Phase 7 added an async
`retrieve` node, so the graph is driven with `ainvoke`. With retrieval disabled
(the default) the node is a pass-through, so the Phase 6 behaviour is unchanged
apart from `retrieve` appearing in the node trace.
"""

from __future__ import annotations

from uuid import uuid4

import pytest
from langgraph.errors import GraphRecursionError

from src.modules.agent.graph import build_graph
from src.modules.agent.state import initial_state
from src.modules.knowledge.retrieval import Evidence
from src.modules.llm.exceptions import ProviderTimeout
from src.modules.llm.provider import LLMConfig, LLMMessage, LLMResult
from tests.conftest import FakeProvider


def _config() -> LLMConfig:
    return LLMConfig(
        model_id="m",
        region="eu-west-2",
        max_output_tokens=256,
        temperature=0.2,
        top_p=0.9,
        timeout_seconds=10,
        max_retries=2,
    )


def _state(**over):
    base = initial_state(
        system_prompt="You are a support agent.",
        input_message="Where is my order?",
        max_generation_attempts=2,
    )
    base.update(over)
    return base


class _ScriptedProvider:
    """Returns each scripted reply in order; an Exception item is raised instead."""

    def __init__(self, *steps):
        self._steps = list(steps)
        self.calls: list[dict] = []

    def generate(self, *, system, messages, config):
        self.calls.append({"system": system, "messages": messages, "config": config})
        step = self._steps.pop(0)
        if isinstance(step, Exception):
            raise step
        return LLMResult(
            text=step,
            input_tokens=1,
            output_tokens=1,
            model_id=config.model_id,
            stop_reason="end_turn",
        )


class _FakeRetriever:
    def __init__(
        self, *, evidence: list[Evidence] | None = None, exc: Exception | None = None
    ):
        self._evidence = evidence or []
        self._exc = exc
        self.calls: list[dict] = []

    async def retrieve(self, *, organisation_id, knowledge_base_ids, model_key, query):
        self.calls.append({"organisation_id": organisation_id, "query": query})
        if self._exc is not None:
            raise self._exc
        return list(self._evidence)


def _grounded_graph(provider, retriever):
    return build_graph(
        provider=provider,
        config=_config(),
        retriever=retriever,
        organisation_id=uuid4(),
        knowledge_base_ids=[uuid4()],
        model_key="m@1024",
    )


@pytest.mark.unit
async def test_compiled_graph_produces_answer_on_happy_path():
    provider = FakeProvider(reply="Your order ships tomorrow.")
    graph = build_graph(provider=provider, config=_config())
    out = await graph.ainvoke(_state(), {"recursion_limit": 25})
    assert out["answer"] == "Your order ships tomorrow."
    assert out["escalate"] is False
    assert out["status"] == "succeeded"
    assert out["token_usage"]["output_tokens"] == 13
    assert "generate" in out["node_trace"]


@pytest.mark.unit
async def test_escalate_marker_routes_to_escalation():
    provider = FakeProvider(reply="ESCALATE: I do not have that order information.")
    graph = build_graph(provider=provider, config=_config())
    out = await graph.ainvoke(_state(), {"recursion_limit": 25})
    assert out["escalate"] is True
    assert out["status"] == "escalated"
    assert out["escalation_reason"] == "uncertain"


@pytest.mark.unit
async def test_empty_answer_triggers_bounded_retry_then_escalation():
    provider = FakeProvider(reply="")
    graph = build_graph(provider=provider, config=_config())
    out = await graph.ainvoke(_state(), {"recursion_limit": 25})
    assert out["escalate"] is True
    assert out["generation_attempts"] == 2
    assert out["status"] == "escalated"


@pytest.mark.unit
async def test_token_usage_accumulates_across_retries():
    provider = FakeProvider(reply="", output_tokens=5, input_tokens=4)
    graph = build_graph(provider=provider, config=_config())
    out = await graph.ainvoke(_state(), {"recursion_limit": 25})
    assert out["token_usage"]["output_tokens"] == 10
    assert out["token_usage"]["input_tokens"] == 8


@pytest.mark.unit
async def test_provider_error_routes_to_escalation_not_a_crash():
    provider = FakeProvider(raise_exc=ProviderTimeout("timed out"))
    graph = build_graph(provider=provider, config=_config())
    out = await graph.ainvoke(_state(), {"recursion_limit": 25})
    assert out["escalate"] is True
    assert out["status"] == "failed"
    assert out["error_category"] == "provider_timeout"


@pytest.mark.unit
async def test_generate_node_sends_system_prompt_and_message():
    provider = FakeProvider()
    graph = build_graph(provider=provider, config=_config())
    await graph.ainvoke(_state(input_message="Refund please"), {"recursion_limit": 25})
    assert provider.calls, "provider was not called"
    call = provider.calls[0]
    assert call["system"] == "You are a support agent."
    assert any(
        isinstance(m, LLMMessage) and m.content == "Refund please"
        for m in call["messages"]
    )


@pytest.mark.unit
async def test_happy_path_node_trace_is_exact():
    """The happy path visits each node once; retrieve is a no-op pass-through."""
    graph = build_graph(provider=FakeProvider(reply="Ok."), config=_config())
    out = await graph.ainvoke(_state(), {"recursion_limit": 25})
    assert out["node_trace"] == [
        "prepare",
        "retrieve",
        "generate",
        "validate",
        "decide_escalation",
    ]


@pytest.mark.unit
async def test_blank_answer_retries_with_feedback_in_system_prompt():
    provider = _ScriptedProvider("   ", "Fixed answer.")
    graph = build_graph(provider=provider, config=_config())
    out = await graph.ainvoke(_state(), {"recursion_limit": 25})
    assert len(provider.calls) == 2
    assert "Previous attempt issue" in provider.calls[1]["system"]
    assert out["answer"] == "Fixed answer."
    assert out["status"] == "succeeded"


@pytest.mark.unit
async def test_overlong_answer_retries_then_escalates_at_cap():
    provider = FakeProvider(reply="x" * 2001)
    graph = build_graph(provider=provider, config=_config())
    out = await graph.ainvoke(_state(), {"recursion_limit": 25})
    assert out["generation_attempts"] == 2
    assert out["status"] == "escalated"
    assert out["escalate"] is True
    assert "under 2000 characters" in provider.calls[1]["system"]


@pytest.mark.unit
@pytest.mark.security
async def test_escalate_marker_only_counts_as_leading_token():
    graph = build_graph(
        provider=FakeProvider(reply="Please do not ESCALATE: ok"), config=_config()
    )
    out = await graph.ainvoke(_state(), {"recursion_limit": 25})
    assert out["status"] == "succeeded"
    assert out["escalate"] is False
    assert "do not ESCALATE" in out["answer"]


@pytest.mark.unit
@pytest.mark.security
async def test_disabled_escalation_strips_marker_from_customer_answer():
    graph = build_graph(
        provider=FakeProvider(reply="ESCALATE: need a human"), config=_config()
    )
    out = await graph.ainvoke(_state(escalation_enabled=False), {"recursion_limit": 25})
    assert out["status"] == "succeeded"
    assert out["escalate"] is False
    assert out["answer"] == "need a human"
    assert "ESCALATE" not in out["answer"]


@pytest.mark.unit
@pytest.mark.security
async def test_recursion_limit_backstops_a_runaway_loop():
    graph = build_graph(provider=FakeProvider(reply=""), config=_config())
    with pytest.raises(GraphRecursionError):
        await graph.ainvoke(_state(max_generation_attempts=50), {"recursion_limit": 5})


@pytest.mark.unit
async def test_attempt_cap_of_one_makes_exactly_one_call():
    provider = FakeProvider(reply="")
    graph = build_graph(provider=provider, config=_config())
    out = await graph.ainvoke(
        _state(max_generation_attempts=1), {"recursion_limit": 25}
    )
    assert len(provider.calls) == 1
    assert out["generation_attempts"] == 1
    assert out["escalate"] is True
    assert out["status"] == "escalated"


@pytest.mark.unit
async def test_provider_failure_after_a_retry_is_failed_not_succeeded():
    provider = _ScriptedProvider("", ProviderTimeout("timed out"))
    graph = build_graph(provider=provider, config=_config())
    out = await graph.ainvoke(_state(), {"recursion_limit": 25})
    assert out["status"] == "failed"
    assert out["escalate"] is True
    assert out["error_category"] == "provider_timeout"


@pytest.mark.unit
@pytest.mark.security
async def test_retrieval_error_escalates():
    """A retrieval failure escalates as `failed` and never reaches generate."""
    provider = FakeProvider(reply="should not be used")
    retriever = _FakeRetriever(exc=RuntimeError("vector store down"))
    graph = _grounded_graph(provider, retriever)
    out = await graph.ainvoke(_state(retrieval_enabled=True), {"recursion_limit": 25})
    # The escalate node reports status "escalated"; the failure is carried by
    # error_category and the "failed" escalation reason.
    assert out["status"] == "escalated"
    assert out["escalate"] is True
    assert out["error_category"] == "retrieval_error"
    assert out["escalation_reason"] == "failed"
    assert "generate" not in out["node_trace"]
    assert provider.calls == []


@pytest.mark.unit
@pytest.mark.security
async def test_invalid_citation_regenerates_then_escalates():
    """An answer that cites a non-existent source is retried once, then escalates."""
    evidence = [
        Evidence(
            label="S1",
            chunk_id=1,
            source_id="src-1",
            content="Orders ship within two days.",
            distance=0.1,
            location="policy.pdf",
            title="Shipping policy",
        )
    ]
    provider = FakeProvider(reply="It ships per [S2].")  # S2 does not exist
    retriever = _FakeRetriever(evidence=evidence)
    graph = _grounded_graph(provider, retriever)
    out = await graph.ainvoke(_state(retrieval_enabled=True), {"recursion_limit": 25})
    assert out["generation_attempts"] == 2
    assert out["status"] == "escalated"
    assert out["escalate"] is True
    assert len(provider.calls) == 2
    assert retriever.calls  # retrieval ran once


@pytest.mark.unit
def test_initial_state_defaults_are_safe():
    state = initial_state(
        system_prompt="s", input_message="m", max_generation_attempts=2
    )
    assert state["escalation_enabled"] is True
    assert state["escalate"] is False
    assert state["generation_attempts"] == 0
    assert state["token_usage"] == {"input_tokens": 0, "output_tokens": 0}
    assert state["node_trace"] == []
    assert state["error_category"] is None
    assert state["retrieval_enabled"] is False
