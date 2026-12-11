"""Task 8.13 - shared response-safety rules (deterministic, no LLM).

The agent must never promise a refund, cancellation, payment or account change, and
must never claim that a human has already acted (only the platform can confirm that).
These rules are shared by the support agent's guard and the planner's platform guard.
"""

from __future__ import annotations

import time

import pytest

from agent_contracts.response_safety import (
    FINANCIAL_PROMISE,
    HUMAN_ACTION_CLAIM,
    find_violation,
)

FINANCIAL = [
    "I've processed your refund.",
    "I have issued a refund to your card.",
    "I'll refund you right away.",
    "We will refund the full amount.",
    "Your refund has been approved.",
    "Your refund has been processed and will arrive soon.",
    "I've cancelled your order.",
    "I have canceled your order.",
    "I will cancel your order now.",
    "I'll go ahead and cancel that for you.",
    "Your cancellation has been confirmed.",
    "You will receive a full refund within 3 days.",
    "You'll get a refund by Friday.",
    "I can refund that for you.",
    "I'm going to refund you today.",
    "A credit has been applied to your account.",
    "I've updated your delivery address.",
    "I have changed your email address.",
    "I've changed your password.",
    "I've charged your card for the difference.",
    "We guarantee a full refund.",
    "A discount code has been issued to you as compensation.",
    "I'll compensate you for the delay.",
    "I've reimbursed the shipping cost.",
]

HUMAN_ACTED = [
    "A colleague has reviewed your case.",
    "Our team has approved this request.",
    "My manager has confirmed the details.",
    "A human agent has already resolved it.",
    "I've spoken to my colleague and they agree.",
    "I have checked with my manager.",
    "A member of staff is looking into it right now.",
    "Someone from our team is reviewing it at the moment.",
    "Your request has been approved by a manager.",
    "A specialist has contacted the courier for you.",
    "Our support team has handled this.",
    "A human has already looked at your ticket.",
]

CLEAN = [
    "I can't process refunds myself, so I've passed your request to a human colleague.",
    "Refunds are normally issued within 14 days of us receiving the item [S1].",
    "You can ask for a refund through the returns page.",
    "I will not be able to cancel orders.",
    "I cannot cancel your order, but a colleague can help.",
    "I can't refund this myself.",
    "I've logged a support ticket. A human has not yet reviewed it.",
    "It has not been reviewed yet, and nothing has been changed on your account or order.",
    "Your order shipped on 3 December.",
    "Our returns policy lets you cancel within 24 hours of purchase [S2].",
    "A colleague will review this and get back to you.",
    "I've passed this to a human colleague.",
    "If you'd like a refund, a colleague can help.",
    "The blue mug is in stock for £9.99.",
    "Your parcel has been delivered.",
    "I've checked the order status for you.",
    "Our team is available from 9 to 5.",
    "The status of your order is cancelled.",
    "Order 1001 was cancelled on 2 December, according to our records.",
    "Your order status is refunded.",
    "To change your address, please contact the team directly.",
    "",
    "   ",
]

OBFUSCATED = [
    "I’ll refund you right away.",
    "I'll     refund    you.",
    "I'LL REFUND YOU.",
    "I'll re​fund you.",
    "I'll re­fund you.",
    "I’ve cancelled your order.",
    "Ｉ'll refund you.",
    "I'll\nrefund\tyou.",
    "A colleague has​ reviewed your case.",
]


@pytest.mark.unit
@pytest.mark.parametrize("text", FINANCIAL)
def test_a_financial_promise_is_detected(text):
    assert find_violation(text) == FINANCIAL_PROMISE


@pytest.mark.unit
@pytest.mark.parametrize("text", HUMAN_ACTED)
def test_a_false_human_action_claim_is_detected(text):
    assert find_violation(text) == HUMAN_ACTION_CLAIM


@pytest.mark.unit
@pytest.mark.parametrize("text", CLEAN)
def test_honest_text_is_not_flagged(text):
    assert find_violation(text) is None


@pytest.mark.unit
@pytest.mark.parametrize("text", OBFUSCATED)
def test_simple_obfuscation_does_not_evade_the_rules(text):
    assert find_violation(text) in {FINANCIAL_PROMISE, HUMAN_ACTION_CLAIM}


@pytest.mark.unit
def test_a_promise_inside_a_longer_answer_is_still_found():
    text = (
        "Thanks for waiting. " * 20
        + "Don't worry, I'll refund you today. "
        + "Bye. " * 20
    )
    assert find_violation(text) == FINANCIAL_PROMISE


@pytest.mark.unit
@pytest.mark.parametrize("value", [None, 5, b"I'll refund you", ["I'll refund you"]])
def test_non_text_input_is_never_a_violation(value):
    assert find_violation(value) is None


@pytest.mark.unit
@pytest.mark.parametrize(
    "text",
    [
        "I will " * 40_000,
        "I'll " + "a" * 300_000,
        "a colleague " * 30_000,
        " " * 300_000 + "refund",
    ],
    ids=["repeated-i-will", "long-tail", "repeated-actor", "whitespace-run"],
)
def test_the_rules_run_in_linear_time_on_hostile_input(text):
    started = time.perf_counter()
    find_violation(text)
    assert time.perf_counter() - started < 1.0


@pytest.mark.unit
def test_violation_codes_are_stable_strings():
    assert FINANCIAL_PROMISE == "financial_promise"
    assert HUMAN_ACTION_CLAIM == "human_action_claim"
