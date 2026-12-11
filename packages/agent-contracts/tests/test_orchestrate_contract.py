"""Task 8.02 - Django to planner contract: OrchestrateRequest and OrchestrateResponse (v1).

RED phase: these names are not in ``agent_contracts.v1`` yet.
"""

from __future__ import annotations

import uuid

import pytest
from pydantic import ValidationError

from agent_contracts.v1 import AgentResponse, OrchestrateRequest, OrchestrateResponse

CONTEXT = {
    "organisation_id": str(uuid.uuid4()),
    "user_id": None,
    "agent_version": 3,
    "conversation_id": str(uuid.uuid4()),
    "allowed_capabilities": ["knowledge.view"],
    "knowledge_base_ids": [],
    "embedding_model_key": "",
    "agent_config": {
        "instructions": "Help.",
        "escalation_enabled": True,
        "max_response_characters": 2000,
    },
}


def request_data(**over) -> dict:
    data = {
        "contract_version": "1.0",
        "correlation_id": "corr-1",
        "context": dict(CONTEXT),
        "message": "Where is my order?",
        "enabled_agent_ids": ["customer-support-agent"],
        "target_agent_id": None,
        "task_payload": None,
    }
    data.update(over)
    return data


def agent_response() -> dict:
    return {
        "contract_version": "1.0",
        "execution_id": str(uuid.uuid4()),
        "agent_id": "customer-support-agent",
        "status": "completed",
        "answer": "Hello.",
        "answer_status": "no_source",
        "citations": [],
        "escalation_required": False,
        "escalation_reason": None,
        "error_code": None,
        "telemetry": {
            "input_tokens": 1,
            "output_tokens": 1,
            "latency_ms": 1,
            "llm_calls": 1,
            "tool_calls": 0,
        },
    }


def response_data(**over) -> dict:
    data = {
        "contract_version": "1.0",
        "root_execution_id": str(uuid.uuid4()),
        "plan_action": "delegate",
        "reason_code": "single_agent",
        "delegated_agent_id": "customer-support-agent",
        "planner_llm_calls": 0,
        "agent_response": agent_response(),
    }
    data.update(over)
    return data


@pytest.mark.unit
def test_request_round_trips():
    request = OrchestrateRequest.model_validate(request_data())
    assert OrchestrateRequest.model_validate_json(request.model_dump_json()) == request


@pytest.mark.unit
@pytest.mark.parametrize("version", ["2.0", "", "1", 1.0])
def test_request_version_is_pinned(version):
    with pytest.raises(ValidationError):
        OrchestrateRequest.model_validate(request_data(contract_version=version))


@pytest.mark.unit
@pytest.mark.parametrize(
    "field",
    ["organisation_id", "user_id", "allowed_capabilities", "budget", "agent_url"],
)
def test_request_forbids_top_level_smuggled_fields(field):
    """Identity and permissions live only inside the signed context, never beside it."""
    data = request_data()
    data[field] = "x"
    with pytest.raises(ValidationError) as info:
        OrchestrateRequest.model_validate(data)
    assert any(e["type"] == "extra_forbidden" for e in info.value.errors())


@pytest.mark.unit
@pytest.mark.parametrize("message", ["", "  ", "x" * 10_001])
def test_request_message_is_bounded(message):
    with pytest.raises(ValidationError):
        OrchestrateRequest.model_validate(request_data(message=message))


@pytest.mark.unit
@pytest.mark.parametrize(
    "ids", [["Bad Id"], ["ab"], ["x" * 65], [f"agent-{i}" for i in range(11)]]
)
def test_enabled_agent_ids_are_validated_and_bounded(ids):
    with pytest.raises(ValidationError):
        OrchestrateRequest.model_validate(request_data(enabled_agent_ids=ids))


@pytest.mark.unit
def test_enabled_agent_ids_may_be_empty():
    """An empty list is valid input; the planner refuses it with a clear reason."""
    assert (
        OrchestrateRequest.model_validate(
            request_data(enabled_agent_ids=[])
        ).enabled_agent_ids
        == []
    )


@pytest.mark.unit
def test_target_agent_id_is_validated():
    with pytest.raises(ValidationError):
        OrchestrateRequest.model_validate(request_data(target_agent_id="NOT VALID"))


@pytest.mark.unit
@pytest.mark.parametrize("correlation_id", ["", "x" * 129])
def test_correlation_id_is_bounded(correlation_id):
    with pytest.raises(ValidationError):
        OrchestrateRequest.model_validate(request_data(correlation_id=correlation_id))


@pytest.mark.unit
def test_response_round_trips_and_embeds_an_agent_response():
    response = OrchestrateResponse.model_validate(response_data())
    assert isinstance(response.agent_response, AgentResponse)
    assert (
        OrchestrateResponse.model_validate_json(response.model_dump_json()) == response
    )


@pytest.mark.unit
@pytest.mark.parametrize(
    "action", ["delegate", "respond", "clarify", "escalate", "refuse"]
)
def test_known_plan_actions(action):
    data = response_data(plan_action=action)
    if action != "delegate":
        data["delegated_agent_id"] = None
    assert OrchestrateResponse.model_validate(data).plan_action == action


@pytest.mark.unit
def test_unknown_plan_action_is_rejected():
    with pytest.raises(ValidationError):
        OrchestrateResponse.model_validate(response_data(plan_action="broadcast"))


@pytest.mark.unit
def test_delegate_requires_the_delegated_agent_to_match_the_agent_response():
    with pytest.raises(ValidationError):
        OrchestrateResponse.model_validate(response_data(delegated_agent_id=None))
    with pytest.raises(ValidationError):
        OrchestrateResponse.model_validate(
            response_data(delegated_agent_id="other-agent")
        )


@pytest.mark.unit
def test_non_delegate_actions_must_not_name_a_delegated_agent():
    with pytest.raises(ValidationError):
        OrchestrateResponse.model_validate(response_data(plan_action="refuse"))


@pytest.mark.unit
def test_response_forbids_extra_fields_and_negative_llm_calls():
    with pytest.raises(ValidationError):
        OrchestrateResponse.model_validate(response_data(debug="x"))
    with pytest.raises(ValidationError):
        OrchestrateResponse.model_validate(response_data(planner_llm_calls=-1))


@pytest.mark.unit
@pytest.mark.parametrize("code", ["Has Space", "UPPER", "", "x" * 65])
def test_reason_code_is_a_safe_token(code):
    with pytest.raises(ValidationError):
        OrchestrateResponse.model_validate(response_data(reason_code=code))
