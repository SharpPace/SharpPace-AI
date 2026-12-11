"""Task 8.01 - agent runtime contract v1: AgentResponse, Citation, telemetry, ErrorEnvelope.

RED phase: the package ``agent_contracts`` does not exist yet, so these fail at import.
"""

from __future__ import annotations

import json
import uuid

import pytest
from pydantic import ValidationError

from agent_contracts.v1 import (
    AgentResponse,
    Citation,
    ErrorEnvelope,
    SafeExecutionTelemetry,
)


def telemetry() -> dict:
    return {
        "input_tokens": 10,
        "output_tokens": 5,
        "latency_ms": 120,
        "llm_calls": 1,
        "tool_calls": 0,
    }


def valid_response(**over) -> dict:
    data = {
        "contract_version": "1.0",
        "execution_id": str(uuid.uuid4()),
        "agent_id": "customer-support-agent",
        "status": "completed",
        "answer": "Our returns window is 30 days [S1].",
        "answer_status": "cited",
        "citations": [
            {
                "label": "S1",
                "display_title": "Returns policy",
                "fetched_at": "2026-12-01T10:00:00Z",
            }
        ],
        "escalation_required": False,
        "escalation_reason": None,
        "error_code": None,
        "telemetry": telemetry(),
    }
    data.update(over)
    return data


@pytest.mark.unit
def test_valid_response_round_trips():
    response = AgentResponse.model_validate(valid_response())
    again = AgentResponse.model_validate_json(response.model_dump_json())
    assert again == response
    assert response.citations[0].label == "S1"


@pytest.mark.unit
@pytest.mark.parametrize("version", ["2.0", "", "1", 1.0])
def test_unsupported_version_is_rejected(version):
    with pytest.raises(ValidationError):
        AgentResponse.model_validate(valid_response(contract_version=version))


@pytest.mark.unit
@pytest.mark.parametrize(
    "status",
    ["completed", "needs_clarification", "escalated", "refused", "failed", "partial"],
)
def test_known_statuses_are_accepted(status):
    data = valid_response(status=status)
    if status == "escalated":
        data.update(
            escalation_required=True,
            escalation_reason="uncertain",
            answer=None,
            answer_status=None,
            citations=[],
        )
    if status == "failed":
        data.update(
            error_code="provider_unavailable",
            answer=None,
            answer_status=None,
            citations=[],
        )
    if status in {"refused", "needs_clarification"}:
        data.update(
            answer="I can't help with that here.",
            answer_status="no_source",
            citations=[],
        )
    assert AgentResponse.model_validate(data).status == status


@pytest.mark.unit
@pytest.mark.parametrize("status", ["ok", "success", "done", "", "COMPLETED"])
def test_unknown_status_is_rejected(status):
    with pytest.raises(ValidationError):
        AgentResponse.model_validate(valid_response(status=status))


@pytest.mark.unit
def test_extra_fields_are_forbidden():
    data = valid_response()
    data["debug_prompt"] = "system prompt text"
    with pytest.raises(ValidationError):
        AgentResponse.model_validate(data)
    data = valid_response()
    data["telemetry"]["raw_prompt"] = "..."
    with pytest.raises(ValidationError):
        AgentResponse.model_validate(data)


@pytest.mark.unit
def test_completed_requires_an_answer():
    with pytest.raises(ValidationError):
        AgentResponse.model_validate(
            valid_response(answer=None, answer_status=None, citations=[])
        )


@pytest.mark.unit
def test_escalated_requires_the_escalation_flag_and_reason():
    base = dict(status="escalated", answer=None, answer_status=None, citations=[])
    with pytest.raises(ValidationError):
        AgentResponse.model_validate(
            valid_response(
                **base, escalation_required=False, escalation_reason="uncertain"
            )
        )
    with pytest.raises(ValidationError):
        AgentResponse.model_validate(
            valid_response(**base, escalation_required=True, escalation_reason=None)
        )


@pytest.mark.unit
def test_failed_requires_a_safe_error_code():
    base = dict(status="failed", answer=None, answer_status=None, citations=[])
    with pytest.raises(ValidationError):
        AgentResponse.model_validate(valid_response(**base, error_code=None))


@pytest.mark.unit
@pytest.mark.parametrize(
    "code",
    [
        "Traceback (most recent call last)",
        "ValueError: db password is hunter2",
        "UPPER",
        "has space",
        "x" * 65,
        "",
    ],
)
def test_error_code_is_a_fixed_safe_token_not_exception_text(code):
    base = dict(status="failed", answer=None, answer_status=None, citations=[])
    with pytest.raises(ValidationError):
        AgentResponse.model_validate(valid_response(**base, error_code=code))


@pytest.mark.unit
def test_answer_length_is_bounded():
    with pytest.raises(ValidationError):
        AgentResponse.model_validate(valid_response(answer="x" * 20_001))


@pytest.mark.unit
def test_citation_list_is_bounded_and_fields_are_safe():
    many = [
        {"label": f"S{i}", "display_title": "t", "fetched_at": "2026-12-01T10:00:00Z"}
        for i in range(1, 22)
    ]
    with pytest.raises(ValidationError):
        AgentResponse.model_validate(valid_response(citations=many))
    with pytest.raises(ValidationError):
        Citation.model_validate(
            {
                "label": "S1",
                "display_title": "t",
                "fetched_at": "2026-12-01T10:00:00Z",
                "chunk_id": 5,
            }
        )
    with pytest.raises(ValidationError):
        Citation.model_validate(
            {"label": "S1", "display_title": "", "fetched_at": "2026-12-01T10:00:00Z"}
        )


@pytest.mark.unit
def test_citation_label_format():
    for bad in ["", "s1", "S", "S0x", "1", "S1 "]:
        with pytest.raises(ValidationError):
            Citation.model_validate(
                {
                    "label": bad,
                    "display_title": "t",
                    "fetched_at": "2026-12-01T10:00:00Z",
                }
            )


@pytest.mark.unit
def test_answer_status_is_one_of_the_phase_7_values():
    with pytest.raises(ValidationError):
        AgentResponse.model_validate(valid_response(answer_status="grounded"))


@pytest.mark.unit
@pytest.mark.parametrize(
    "field", ["input_tokens", "output_tokens", "latency_ms", "llm_calls", "tool_calls"]
)
def test_telemetry_counts_are_non_negative_ints(field):
    data = telemetry()
    data[field] = -1
    with pytest.raises(ValidationError):
        SafeExecutionTelemetry.model_validate(data)
    data[field] = "3"
    with pytest.raises(ValidationError):
        SafeExecutionTelemetry.model_validate(data)


@pytest.mark.unit
def test_serialised_response_has_no_prompt_or_secret_fields():
    payload = json.loads(
        AgentResponse.model_validate(valid_response()).model_dump_json()
    )
    forbidden = {
        "prompt",
        "system_prompt",
        "secret",
        "token",
        "credentials",
        "traceback",
    }
    assert forbidden.isdisjoint(payload)
    assert forbidden.isdisjoint(payload["telemetry"])


@pytest.mark.unit
def test_error_envelope_shape_and_safety():
    envelope = ErrorEnvelope.model_validate(
        {
            "contract_version": "1.0",
            "error_code": "invalid_signature",
            "message": "Request could not be authenticated.",
            "correlation_id": "corr-1",
        }
    )
    assert envelope.error_code == "invalid_signature"
    with pytest.raises(ValidationError):
        ErrorEnvelope.model_validate(
            {
                "contract_version": "1.0",
                "error_code": "invalid_signature",
                "message": "x",
                "correlation_id": "c",
                "stack": "trace",
            }
        )
    with pytest.raises(ValidationError):
        ErrorEnvelope.model_validate(
            {
                "contract_version": "1.0",
                "error_code": "Bad Code!",
                "message": "x",
                "correlation_id": "c",
            }
        )
