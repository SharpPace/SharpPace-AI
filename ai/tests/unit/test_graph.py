"""Task 6.05 — LangGraph foundation: state, nodes, bounded flow, error paths.

The graph is built with an injected provider so it runs without a network. The
per-run attempt cap lives in the state (set by initial_state), so build_graph
takes no attempt argument.
"""

from __future__ import annotations

import pytest
from langgraph.errors import GraphRecursionError

from src.modules.agent.graph import build_graph
from src.modules.agent.state import initial_state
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


@pytest.mark.unit
def test_compiled_graph_produces_answer_on_happy_path():
    """A healthy provider yields an answer, no escalation, succeeded status."""
    provider = FakeProvider(reply="Your order ships tomorrow.")
    graph = build_graph(provider=provider, config=_config())
    out = graph.invoke(_state(), {"recursion_limit": 25})
    assert out["answer"] == "Your order ships tomorrow."
    assert out["escalate"] is False
    assert out["status"] == "succeeded"
    assert out["token_usage"]["output_tokens"] == 13
    assert "generate" in out["node_trace"]


@pytest.mark.unit
def test_escalate_marker_routes_to_escalation():
    """A model reply starting with ESCALATE: escalates with an 'uncertain' reason."""
    provider = FakeProvider(reply="ESCALATE: I do not have that order information.")
    graph = build_graph(provider=provider, config=_config())
    out = graph.invoke(_state(), {"recursion_limit": 25})
    assert out["escalate"] is True
    assert out["status"] == "escalated"
    assert out["escalation_reason"] == "uncertain"


@pytest.mark.unit
def test_empty_answer_triggers_bounded_retry_then_escalation():
    """Invalid (empty) output retries up to the cap, then escalates."""
    provider = FakeProvider(reply="")  # always invalid output
    graph = build_graph(provider=provider, config=_config())
    out = graph.invoke(_state(), {"recursion_limit": 25})
    assert out["escalate"] is True
    assert out["generation_attempts"] == 2  # stopped at the cap, did not loop forever
    assert out["status"] == "escalated"


@pytest.mark.unit
def test_token_usage_accumulates_across_retries():
    """Each generate attempt adds to the running token totals."""
    provider = FakeProvider(reply="", output_tokens=5, input_tokens=4)
    graph = build_graph(provider=provider, config=_config())
    out = graph.invoke(_state(), {"recursion_limit": 25})
    assert out["token_usage"]["output_tokens"] == 10  # two attempts x 5
    assert out["token_usage"]["input_tokens"] == 8


@pytest.mark.unit
def test_provider_error_routes_to_escalation_not_a_crash():
    """A provider timeout inside a node escalates as failed, never as success."""
    provider = FakeProvider(raise_exc=ProviderTimeout("timed out"))
    graph = build_graph(provider=provider, config=_config())
    out = graph.invoke(_state(), {"recursion_limit": 25})
    assert out["escalate"] is True
    assert out["status"] == "failed"
    assert out["error_category"] == "provider_timeout"


@pytest.mark.unit
def test_generate_node_sends_system_prompt_and_message():
    """The generate node passes the system prompt and customer message on."""
    provider = FakeProvider()
    graph = build_graph(provider=provider, config=_config())
    graph.invoke(_state(input_message="Refund please"), {"recursion_limit": 25})
    assert provider.calls, "provider was not called"
    call = provider.calls[0]
    assert call["system"] == "You are a support agent."
    assert any(
        isinstance(m, LLMMessage) and m.content == "Refund please"
        for m in call["messages"]
    )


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


@pytest.mark.unit
def test_happy_path_node_trace_is_exact():
    """G1: the happy path visits each node once, in order."""
    graph = build_graph(provider=FakeProvider(reply="Ok."), config=_config())
    out = graph.invoke(_state(), {"recursion_limit": 25})
    assert out["node_trace"] == ["prepare", "generate", "validate", "decide_escalation"]


@pytest.mark.unit
def test_blank_answer_retries_with_feedback_in_system_prompt():
    """G2: a blank answer is retried, and the retry carries the validation feedback."""
    provider = _ScriptedProvider("   ", "Fixed answer.")
    graph = build_graph(provider=provider, config=_config())
    out = graph.invoke(_state(), {"recursion_limit": 25})
    assert len(provider.calls) == 2
    assert "Previous attempt issue" in provider.calls[1]["system"]
    assert out["answer"] == "Fixed answer."
    assert out["status"] == "succeeded"


@pytest.mark.unit
def test_overlong_answer_retries_then_escalates_at_cap():
    """G3: an over-limit answer is retried with feedback, then escalates."""
    provider = FakeProvider(reply="x" * 2001)
    graph = build_graph(provider=provider, config=_config())
    out = graph.invoke(_state(), {"recursion_limit": 25})
    assert out["generation_attempts"] == 2
    assert out["status"] == "escalated"
    assert out["escalate"] is True
    assert "under 2000 characters" in provider.calls[1]["system"]


@pytest.mark.unit
@pytest.mark.security
def test_escalate_marker_only_counts_as_leading_token():
    """G4: ESCALATE: in the middle of an answer does not trigger escalation."""
    graph = build_graph(
        provider=FakeProvider(reply="Please do not ESCALATE: ok"), config=_config()
    )
    out = graph.invoke(_state(), {"recursion_limit": 25})
    assert out["status"] == "succeeded"
    assert out["escalate"] is False
    assert "do not ESCALATE" in out["answer"]


@pytest.mark.unit
@pytest.mark.security
def test_disabled_escalation_strips_marker_from_customer_answer():
    """G5: with escalation disabled the marker never reaches the customer."""
    graph = build_graph(
        provider=FakeProvider(reply="ESCALATE: need a human"), config=_config()
    )
    out = graph.invoke(_state(escalation_enabled=False), {"recursion_limit": 25})
    assert out["status"] == "succeeded"
    assert out["escalate"] is False
    assert out["answer"] == "need a human"
    assert "ESCALATE" not in out["answer"]


@pytest.mark.unit
@pytest.mark.security
def test_recursion_limit_backstops_a_runaway_loop():
    """G6: even with a high attempt cap, the step limit stops a runaway loop."""
    graph = build_graph(provider=FakeProvider(reply=""), config=_config())
    with pytest.raises(GraphRecursionError):
        graph.invoke(_state(max_generation_attempts=50), {"recursion_limit": 5})


@pytest.mark.unit
def test_attempt_cap_of_one_makes_exactly_one_call():
    """G7: a cap of one attempt calls the provider once, then escalates."""
    provider = FakeProvider(reply="")
    graph = build_graph(provider=provider, config=_config())
    out = graph.invoke(_state(max_generation_attempts=1), {"recursion_limit": 25})
    assert len(provider.calls) == 1
    assert out["generation_attempts"] == 1
    assert out["escalate"] is True
    assert out["status"] == "escalated"


@pytest.mark.unit
def test_provider_failure_after_a_retry_is_failed_not_succeeded():
    """G8: a blank first answer followed by a provider error ends as failed."""
    provider = _ScriptedProvider("", ProviderTimeout("timed out"))
    graph = build_graph(provider=provider, config=_config())
    out = graph.invoke(_state(), {"recursion_limit": 25})
    assert out["status"] == "failed"
    assert out["status"] != "succeeded"
    assert out["escalate"] is True
    assert out["error_category"] == "provider_timeout"


@pytest.mark.unit
def test_initial_state_defaults_are_safe():
    """G9: a fresh state starts with escalation on and no attempts or tokens."""
    state = initial_state(
        system_prompt="s", input_message="m", max_generation_attempts=2
    )
    assert state["escalation_enabled"] is True
    assert state["escalate"] is False
    assert state["generation_attempts"] == 0
    assert state["token_usage"] == {"input_tokens": 0, "output_tokens": 0}
    assert state["node_trace"] == []
    assert state["error_category"] is None
