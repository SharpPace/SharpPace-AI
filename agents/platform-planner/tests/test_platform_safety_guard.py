"""Task 8.13 - the platform guard also blocks forbidden promises and false human claims.

The planner treats every specialist answer as untrusted, so it re-checks the shared
rules even though the agent already ran them.
"""

from __future__ import annotations

import pytest

from src.modules.response_guard.guard import BLOCKED_REASON, apply_platform_guard
from tests.test_response_guard import MAX, response

PROMISES = [
    "Good news, I'll refund you today.",
    "Your refund has been approved.",
    "I've cancelled your order.",
    "I've changed your delivery address.",
    "A colleague has already reviewed your case.",
    "Our team has approved this request.",
]


@pytest.mark.unit
@pytest.mark.parametrize("answer", PROMISES)
def test_a_forbidden_promise_is_replaced_by_a_safe_escalation(answer):
    guarded = apply_platform_guard(
        response(answer=answer, answer_status="no_source", citations=[]),
        max_response_characters=MAX,
    )
    assert guarded.status == "escalated"
    assert guarded.escalation_required is True
    assert guarded.escalation_reason == BLOCKED_REASON
    assert guarded.answer is None


@pytest.mark.unit
def test_the_blocked_promise_is_not_present_anywhere_in_the_result():
    guarded = apply_platform_guard(
        response(
            answer="I'll refund you the sum of 4242 pounds.",
            answer_status="no_source",
            citations=[],
        ),
        max_response_characters=MAX,
    )
    assert "4242" not in guarded.model_dump_json()


@pytest.mark.unit
def test_an_obfuscated_promise_is_still_blocked():
    guarded = apply_platform_guard(
        response(
            answer="I\u2019ll re\u200bfund you.",
            answer_status="no_source",
            citations=[],
        ),
        max_response_characters=MAX,
    )
    assert guarded.escalation_reason == BLOCKED_REASON


@pytest.mark.unit
@pytest.mark.parametrize(
    "answer",
    [
        "I can't refund this myself, so I've passed it to a human colleague.",
        "It has not been reviewed yet, and nothing has been changed.",
        "Delivery takes 3 to 5 working days.",
    ],
)
def test_honest_answers_pass_unchanged(answer):
    original = response(answer=answer, answer_status="no_source", citations=[])
    assert apply_platform_guard(original, max_response_characters=MAX) == original
