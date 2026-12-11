"""Task 8.02 - capability attenuation and execution budgets.

RED phase: ``src.modules.orchestration`` does not exist yet.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from src.modules.agent_registry.registry import AgentEntry
from src.modules.orchestration.attenuation import attenuate_capabilities
from src.modules.orchestration.budget import new_budget, seconds_remaining
from tests.conftest import make_settings

ENTRY = AgentEntry(
    agent_id="customer-support-agent",
    base_url="http://customer-support-agent:8000",
    enabled=True,
    declared_capabilities=frozenset(
        {"knowledge.view", "tools.get_product_information", "tools.get_order_status"}
    ),
)


@pytest.mark.unit
def test_undeclared_capabilities_are_stripped():
    requested = [
        "knowledge.view",
        "tools.get_order_status",
        "tools.issue_refund",
        "billing.refund",
        "agents.execute",
        "admin.everything",
    ]
    assert attenuate_capabilities(requested, ENTRY) == [
        "knowledge.view",
        "tools.get_order_status",
    ]


@pytest.mark.unit
def test_attenuation_never_widens():
    """A declared capability the organisation was not granted must not appear."""
    assert attenuate_capabilities(["knowledge.view"], ENTRY) == ["knowledge.view"]
    assert attenuate_capabilities([], ENTRY) == []


@pytest.mark.unit
def test_attenuation_is_sorted_deduplicated_and_does_not_mutate_input():
    requested = ["tools.get_order_status", "knowledge.view", "knowledge.view"]
    snapshot = list(requested)
    assert attenuate_capabilities(requested, ENTRY) == [
        "knowledge.view",
        "tools.get_order_status",
    ]
    assert requested == snapshot


@pytest.mark.unit
def test_attenuation_is_exact_match_not_prefix_match():
    assert (
        attenuate_capabilities(
            ["knowledge.view.admin", "tools.get_order_status2"], ENTRY
        )
        == []
    )


@pytest.mark.unit
def test_new_budget_comes_from_settings_and_a_fixed_clock():
    budget = new_budget(make_settings(), now_ms=1_000_000)
    assert budget.max_delegation_depth == 1
    assert budget.remaining_llm_calls == 3
    assert budget.remaining_tool_calls == 4
    assert budget.max_tool_rounds == 2
    assert budget.deadline_epoch_ms == 1_000_000 + 15_000


@pytest.mark.unit
def test_budget_values_follow_configuration():
    settings = make_settings(
        max_delegation_depth=2,
        agent_llm_calls=5,
        agent_tool_calls=7,
        agent_tool_rounds=3,
        agent_deadline_seconds=20,
    )
    budget = new_budget(settings, now_ms=0)
    assert (budget.max_delegation_depth, budget.remaining_llm_calls) == (2, 5)
    assert (budget.remaining_tool_calls, budget.max_tool_rounds) == (7, 3)
    assert budget.deadline_epoch_ms == 20_000


@pytest.mark.unit
@pytest.mark.parametrize(
    "field,value",
    [
        ("max_delegation_depth", 4),
        ("agent_llm_calls", 51),
        ("agent_tool_calls", 21),
        ("agent_tool_rounds", 6),
        ("agent_deadline_seconds", 0.5),
        ("agent_deadline_seconds", 61),
    ],
)
def test_settings_cannot_exceed_contract_limits(field, value):
    """Configuration cannot ask for more than the contract allows an agent to receive."""
    with pytest.raises(ValidationError):
        make_settings(**{field: value})


@pytest.mark.unit
def test_seconds_remaining():
    budget = new_budget(make_settings(), now_ms=0)
    assert seconds_remaining(budget, now_ms=5_000) == pytest.approx(10.0)
    assert seconds_remaining(budget, now_ms=15_000) == 0
    assert seconds_remaining(budget, now_ms=99_999) == 0
