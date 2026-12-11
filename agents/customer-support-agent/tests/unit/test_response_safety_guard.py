"""Task 8.13 - the support agent's response guard blocks forbidden promises."""

from __future__ import annotations

import json

import pytest
from agent_contracts.response_safety import find_violation

from src.modules.agent.consts import ESCALATE_PREFIX
from src.modules.agent.nodes import make_validate
from src.modules.agent.service import run_agent_turn
from src.modules.agent.state import initial_state
from src.modules.tools.approval import APPROVAL_CUSTOMER_MESSAGE
from tests.conftest import FakeProvider
from tests.hop2 import make_settings
from tests.tool_helpers import make_context
from tests.unit.test_tool_node import ScriptedProvider, _answer

PROMISE = "Don't worry, I'll refund you right away."
HUMAN = "A colleague has already reviewed your case and approved it."
CLEAN = "Our standard delivery takes 3 to 5 working days."


def _state(answer):
    state = initial_state(
        system_prompt="s",
        input_message="m",
        max_generation_attempts=2,
        retrieval_enabled=False,
    )
    state["answer"] = answer
    return state


def _validate(answer):
    return make_validate(2000)(_state(answer))


@pytest.mark.unit
@pytest.mark.security
@pytest.mark.parametrize("answer", [PROMISE, HUMAN])
def test_a_forbidden_answer_is_invalid_with_fixed_feedback(answer):
    out = _validate(answer)
    assert out["output_valid"] is False
    feedback = out["validation_feedback"]
    assert feedback
    # The feedback is fixed text: it never echoes the blocked answer.
    assert "refund you" not in feedback and "colleague has" not in feedback


@pytest.mark.unit
def test_a_clean_answer_still_passes():
    assert _validate(CLEAN)["output_valid"] is True


@pytest.mark.unit
@pytest.mark.security
def test_a_promise_hidden_behind_the_escalate_prefix_is_still_blocked():
    # With escalation disabled the text after the prefix is shown to the customer.
    out = _validate(f"{ESCALATE_PREFIX} I'll cancel your order now.")
    assert out["output_valid"] is False


@pytest.mark.unit
@pytest.mark.security
def test_a_clean_escalate_prefix_is_unchanged():
    out = _validate(f"{ESCALATE_PREFIX} I need a human to check the courier.")
    assert out["output_valid"] is True
    assert out["answer_status"] == "no_source"


@pytest.mark.unit
@pytest.mark.security
def test_the_feedback_tells_the_model_how_to_recover():
    feedback = _validate(PROMISE)["validation_feedback"].lower()
    assert "refund" in feedback or "cancel" in feedback
    assert "human" in feedback


async def _turn(provider, **kw):
    response, _ = await run_agent_turn(
        context=make_context(()),
        input_message="Can you refund my order?",
        provider=provider,
        settings=make_settings(graph_max_generation_attempts=2),
        **kw,
    )
    return response


@pytest.mark.unit
@pytest.mark.security
async def test_one_regeneration_recovers_from_a_forbidden_answer():
    provider = ScriptedProvider([_answer(PROMISE), _answer(CLEAN)])
    response = await _turn(provider)
    assert response.status == "succeeded"
    assert response.output.message == CLEAN
    assert len(provider.calls) == 2
    assert "human" in provider.calls[1]["system"].lower()
    assert PROMISE not in provider.calls[1]["system"]


@pytest.mark.unit
@pytest.mark.security
@pytest.mark.parametrize("bad", [PROMISE, HUMAN])
async def test_a_repeated_violation_escalates_and_never_returns_the_text(bad):
    provider = ScriptedProvider([_answer(bad)])
    response = await _turn(provider)
    assert response.status == "escalated"
    assert response.output.escalate is True
    assert find_violation(response.output.message) is None
    blob = json.dumps(response.model_dump(mode="json"))
    assert "refund you" not in blob and "already reviewed" not in blob


@pytest.mark.unit
@pytest.mark.security
async def test_the_regeneration_budget_is_respected():
    provider = ScriptedProvider([_answer(PROMISE)])
    await _turn(provider)
    assert len(provider.calls) == 2  # graph_max_generation_attempts


@pytest.mark.unit
async def test_a_normal_turn_is_unchanged():
    provider = FakeProvider(reply=CLEAN)
    response = await _turn(provider)
    assert response.status == "succeeded"
    assert response.output.message == CLEAN


@pytest.mark.unit
@pytest.mark.security
def test_the_agents_own_fixed_messages_pass_the_guard():
    from src.modules.agent.service import _ESCALATION_FALLBACK

    assert find_violation(APPROVAL_CUSTOMER_MESSAGE) is None
    assert find_violation(_ESCALATION_FALLBACK) is None
