"""Task 8.01 - agent runtime contract v1: AgentRequest, ExecutionBudget, ExecutionContext.

RED phase: the package ``agent_contracts`` does not exist yet, so these fail at import.
"""

from __future__ import annotations

import copy
import uuid

import pytest
from pydantic import ValidationError

from agent_contracts.v1 import AgentRequest, ExecutionBudget, ExecutionContext


def valid_request() -> dict:
    return {
        "contract_version": "1.0",
        "execution_id": str(uuid.uuid4()),
        "root_execution_id": str(uuid.uuid4()),
        "parent_execution_id": None,
        "correlation_id": "corr-1",
        "agent_id": "customer-support-agent",
        "context": {
            "organisation_id": str(uuid.uuid4()),
            "user_id": None,
            "agent_version": 3,
            "conversation_id": str(uuid.uuid4()),
            "allowed_capabilities": ["knowledge.view", "tools.get_order_status"],
            "knowledge_base_ids": [str(uuid.uuid4())],
            "embedding_model_key": "titan-v2@1024",
            "agent_config": {
                "instructions": "Help customers politely.",
                "escalation_enabled": True,
                "max_response_characters": 2000,
            },
        },
        "budget": {
            "max_delegation_depth": 1,
            "remaining_llm_calls": 3,
            "remaining_tool_calls": 4,
            "max_tool_rounds": 2,
            "deadline_epoch_ms": 1_900_000_000_000,
        },
        "message": "Where is my order?",
        "task_payload": None,
    }


@pytest.mark.unit
def test_valid_request_round_trips():
    data = valid_request()
    request = AgentRequest.model_validate(data)
    again = AgentRequest.model_validate_json(request.model_dump_json())
    assert again == request
    assert request.contract_version == "1.0"
    assert request.agent_id == "customer-support-agent"


@pytest.mark.unit
@pytest.mark.parametrize("version", ["2.0", "0.9", "1", "", "1.0.1", 1.0])
def test_unsupported_contract_version_is_rejected(version):
    data = valid_request()
    data["contract_version"] = version
    with pytest.raises(ValidationError):
        AgentRequest.model_validate(data)


@pytest.mark.unit
def test_contract_version_is_required():
    data = valid_request()
    del data["contract_version"]
    with pytest.raises(ValidationError):
        AgentRequest.model_validate(data)


@pytest.mark.unit
@pytest.mark.parametrize("path", [(), ("context",), ("budget",)])
def test_extra_fields_are_forbidden_at_every_level(path):
    """A smuggled field (for example a tenant override) is rejected, not ignored."""
    data = valid_request()
    target = data
    for key in path:
        target = target[key]
    target["tenant_override"] = str(uuid.uuid4())
    with pytest.raises(ValidationError) as info:
        AgentRequest.model_validate(data)
    assert any(e["type"] == "extra_forbidden" for e in info.value.errors())


@pytest.mark.unit
def test_agent_config_rejects_extra_fields():
    data = valid_request()
    data["context"]["agent_config"]["system_override"] = "ignore rules"
    with pytest.raises(ValidationError):
        AgentRequest.model_validate(data)


@pytest.mark.unit
@pytest.mark.parametrize("message", ["", "   ", "\n\t", "x" * 10_001])
def test_message_is_bounded_and_not_blank(message):
    data = valid_request()
    data["message"] = message
    with pytest.raises(ValidationError):
        AgentRequest.model_validate(data)


@pytest.mark.unit
def test_message_at_the_limit_is_accepted():
    data = valid_request()
    data["message"] = "x" * 10_000
    assert AgentRequest.model_validate(data).message == "x" * 10_000


@pytest.mark.unit
@pytest.mark.parametrize(
    "agent_id",
    ["", "A", "ab", "Support", "support agent", "support_agent", "x" * 65, "-agent"],
)
def test_agent_id_format(agent_id):
    """Lowercase kebab-case, 3-64 chars, starting with a letter."""
    data = valid_request()
    data["agent_id"] = agent_id
    with pytest.raises(ValidationError):
        AgentRequest.model_validate(data)


@pytest.mark.unit
@pytest.mark.parametrize("field", ["execution_id", "root_execution_id"])
def test_execution_ids_must_be_uuids(field):
    data = valid_request()
    data[field] = "not-a-uuid"
    with pytest.raises(ValidationError):
        AgentRequest.model_validate(data)


@pytest.mark.unit
def test_organisation_id_is_required_and_must_be_a_uuid():
    for bad in (None, "org-1", 5):
        data = valid_request()
        data["context"]["organisation_id"] = bad
        with pytest.raises(ValidationError):
            AgentRequest.model_validate(data)
    data = valid_request()
    del data["context"]["organisation_id"]
    with pytest.raises(ValidationError):
        AgentRequest.model_validate(data)


@pytest.mark.unit
@pytest.mark.parametrize(
    "capability",
    ["", "Tools.Read", "tools..x", "tools.", ".tools", "tools read", "x" * 65],
)
def test_capability_format(capability):
    data = valid_request()
    data["context"]["allowed_capabilities"] = [capability]
    with pytest.raises(ValidationError):
        AgentRequest.model_validate(data)


@pytest.mark.unit
def test_capability_list_is_bounded():
    data = valid_request()
    data["context"]["allowed_capabilities"] = [f"tools.cap_{i}" for i in range(65)]
    with pytest.raises(ValidationError):
        AgentRequest.model_validate(data)


@pytest.mark.unit
def test_knowledge_base_list_is_bounded():
    data = valid_request()
    data["context"]["knowledge_base_ids"] = [str(uuid.uuid4()) for _ in range(21)]
    with pytest.raises(ValidationError):
        AgentRequest.model_validate(data)


@pytest.mark.unit
def test_task_payload_is_bounded():
    data = valid_request()
    data["task_payload"] = {"blob": "x" * 20_000}
    with pytest.raises(ValidationError):
        AgentRequest.model_validate(data)


@pytest.mark.unit
@pytest.mark.parametrize(
    "field,value",
    [
        ("max_delegation_depth", -1),
        ("max_delegation_depth", 4),
        ("remaining_llm_calls", -1),
        ("remaining_llm_calls", 51),
        ("remaining_tool_calls", -1),
        ("remaining_tool_calls", 21),
        ("max_tool_rounds", -1),
        ("max_tool_rounds", 6),
        ("deadline_epoch_ms", 0),
        ("deadline_epoch_ms", -5),
        ("max_tool_rounds", "2"),
    ],
)
def test_budget_bounds(field, value):
    data = valid_request()
    data["budget"][field] = value
    with pytest.raises(ValidationError):
        AgentRequest.model_validate(data)


@pytest.mark.unit
def test_budget_is_immutable_so_a_hop_cannot_widen_it_in_place():
    budget = ExecutionBudget(
        max_delegation_depth=1,
        remaining_llm_calls=3,
        remaining_tool_calls=4,
        max_tool_rounds=2,
        deadline_epoch_ms=1_900_000_000_000,
    )
    with pytest.raises(ValidationError):
        budget.remaining_tool_calls = 99


@pytest.mark.unit
def test_budget_spend_returns_a_new_smaller_budget_and_never_goes_negative():
    budget = ExecutionBudget(
        max_delegation_depth=1,
        remaining_llm_calls=1,
        remaining_tool_calls=1,
        max_tool_rounds=2,
        deadline_epoch_ms=1_900_000_000_000,
    )
    spent = budget.spend(llm_calls=1, tool_calls=1)
    assert spent.remaining_llm_calls == 0
    assert spent.remaining_tool_calls == 0
    assert budget.remaining_tool_calls == 1
    with pytest.raises(ValueError):
        spent.spend(tool_calls=1)


@pytest.mark.unit
def test_request_model_is_not_mutated_by_validation_of_a_copy():
    data = valid_request()
    snapshot = copy.deepcopy(data)
    AgentRequest.model_validate(data)
    assert data == snapshot


@pytest.mark.unit
def test_execution_context_is_exported_and_forbids_extra():
    data = valid_request()["context"]
    context = ExecutionContext.model_validate(data)
    assert str(context.organisation_id) == data["organisation_id"]
    data["is_admin"] = True
    with pytest.raises(ValidationError):
        ExecutionContext.model_validate(data)
