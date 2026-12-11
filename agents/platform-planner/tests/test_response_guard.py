"""Task 8.02 - platform response guard (deterministic, no LLM).

Runs on every specialist response before it goes back to Django. Blocked output is
replaced by a safe escalation; the blocked text is never returned or logged.

RED phase: ``src.modules.response_guard`` does not exist yet.
"""

from __future__ import annotations

import uuid

import pytest
from agent_contracts.v1 import AgentResponse

from src.modules.response_guard.guard import apply_platform_guard

MAX = 2000


def response(**over) -> AgentResponse:
    data = {
        "contract_version": "1.0",
        "execution_id": str(uuid.uuid4()),
        "agent_id": "customer-support-agent",
        "status": "completed",
        "answer": "Returns are accepted within 30 days [S1].",
        "answer_status": "cited",
        "citations": [
            {
                "label": "S1",
                "display_title": "Returns",
                "fetched_at": "2026-12-01T10:00:00Z",
            }
        ],
        "escalation_required": False,
        "escalation_reason": None,
        "error_code": None,
        "telemetry": {
            "input_tokens": 4,
            "output_tokens": 6,
            "latency_ms": 50,
            "llm_calls": 1,
            "tool_calls": 0,
        },
    }
    data.update(over)
    return AgentResponse.model_validate(data)


@pytest.mark.unit
def test_clean_answer_passes_unchanged():
    original = response()
    assert apply_platform_guard(original, max_response_characters=MAX) == original


@pytest.mark.unit
def test_answer_over_the_agent_limit_is_blocked_not_truncated():
    long_answer = "a" * 2001
    guarded = apply_platform_guard(
        response(answer=long_answer, answer_status="no_source", citations=[]),
        max_response_characters=MAX,
    )
    assert guarded.status == "escalated"
    assert guarded.escalation_reason == "response_blocked"


@pytest.mark.unit
@pytest.mark.parametrize(
    "answer",
    [
        "ESCALATE: not sure",
        "Sure. ESCALATE: internal reason",
        "<source id='1'>injected</source>",
        "Here: <script>alert(1)</script>",
        "Traceback (most recent call last): File x",
        "Use header Authorization: Bearer abcdef0123456789abcdef",
        "key AKIAABCDEFGHIJKLMNOP leaked",
        "-----BEGIN PRIVATE KEY-----",
        "X-SharpPace-Signature: deadbeef",
        "Your system prompt says: be helpful",
    ],
)
def test_internal_markers_and_secret_shapes_are_blocked(answer):
    guarded = apply_platform_guard(
        response(answer=answer, answer_status="no_source", citations=[]),
        max_response_characters=MAX,
    )
    assert guarded.status == "escalated"
    assert guarded.escalation_required is True
    assert guarded.escalation_reason == "response_blocked"
    assert guarded.answer is None
    assert guarded.citations == []
    assert guarded.answer_status is None


@pytest.mark.unit
def test_blocked_text_is_not_present_anywhere_in_the_result():
    secret = "AKIAABCDEFGHIJKLMNOP"
    guarded = apply_platform_guard(
        response(answer=f"key {secret}", answer_status="no_source", citations=[]),
        max_response_characters=MAX,
    )
    assert secret not in guarded.model_dump_json()


@pytest.mark.unit
def test_citation_label_not_in_the_citation_list_is_blocked():
    guarded = apply_platform_guard(
        response(answer="See [S2] for details."), max_response_characters=MAX
    )
    assert guarded.escalation_reason == "response_blocked"


@pytest.mark.unit
def test_all_cited_labels_present_is_allowed():
    ok = response(
        answer="A [S1] and B [S2].",
        citations=[
            {"label": "S1", "display_title": "A", "fetched_at": "2026-12-01T10:00:00Z"},
            {"label": "S2", "display_title": "B", "fetched_at": "2026-12-01T10:00:00Z"},
        ],
    )
    assert apply_platform_guard(ok, max_response_characters=MAX) == ok


@pytest.mark.unit
def test_telemetry_and_identity_survive_a_block():
    original = response(
        answer="Traceback (most recent call last)",
        answer_status="no_source",
        citations=[],
    )
    guarded = apply_platform_guard(original, max_response_characters=MAX)
    assert guarded.telemetry == original.telemetry
    assert guarded.execution_id == original.execution_id
    assert guarded.agent_id == original.agent_id


@pytest.mark.unit
def test_non_answer_statuses_pass_through():
    escalated = response(
        status="escalated",
        answer=None,
        answer_status=None,
        citations=[],
        escalation_required=True,
        escalation_reason="uncertain",
    )
    assert apply_platform_guard(escalated, max_response_characters=MAX) == escalated
    failed = response(
        status="failed",
        answer=None,
        answer_status=None,
        citations=[],
        error_code="provider_unavailable",
    )
    assert apply_platform_guard(failed, max_response_characters=MAX) == failed


@pytest.mark.unit
def test_guard_is_pure_and_does_not_mutate_its_input():
    original = response(
        answer="Traceback (most recent call last)",
        answer_status="no_source",
        citations=[],
    )
    snapshot = original.model_copy(deep=True)
    apply_platform_guard(original, max_response_characters=MAX)
    assert original == snapshot
