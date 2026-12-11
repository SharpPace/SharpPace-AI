"""Task 8.03 - passive health: a circuit breaker fed by real delegation outcomes.

RED phase: ``src.modules.agent_registry.health`` and ``create_app(health_clock=...)`` do
not exist yet.
"""

from __future__ import annotations

import httpx
import pytest

from src.main import create_app
from src.modules.agent_registry.health import AgentHealthTracker
from src.modules.agent_registry.registry import AgentEntry, AgentRegistry
from tests.conftest import (
    SUPPORT,
    AgentStub,
    make_settings,
    orchestrate_payload,
    post_orchestrate,
)


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def tracker(clock: Clock, **over) -> AgentHealthTracker:
    return AgentHealthTracker(
        failure_threshold=3, cooldown_seconds=30, clock=clock, **over
    )


def registry_with(health: AgentHealthTracker) -> AgentRegistry:
    entry = AgentEntry(
        SUPPORT,
        "http://customer-support-agent:8000",
        True,
        frozenset({"knowledge.view"}),
    )
    return AgentRegistry([entry], health=health)


@pytest.mark.unit
def test_failures_below_the_threshold_keep_the_agent_available():
    clock = Clock()
    health = tracker(clock)
    registry = registry_with(health)
    health.record_failure(SUPPORT, "agent_timeout")
    health.record_failure(SUPPORT, "agent_timeout")
    assert registry.available(SUPPORT) is not None


@pytest.mark.unit
def test_reaching_the_threshold_opens_the_breaker():
    clock = Clock()
    health = tracker(clock)
    registry = registry_with(health)
    for _ in range(3):
        health.record_failure(SUPPORT, "agent_unavailable")
    assert health.is_open(SUPPORT) is True
    assert registry.available(SUPPORT) is None


@pytest.mark.unit
def test_breaker_closes_for_a_trial_after_the_cooldown_and_closes_on_success():
    clock = Clock()
    health = tracker(clock)
    registry = registry_with(health)
    for _ in range(3):
        health.record_failure(SUPPORT, "agent_error")
    clock.now += 29
    assert registry.available(SUPPORT) is None
    clock.now += 2
    assert registry.available(SUPPORT) is not None
    health.record_success(SUPPORT)
    health.record_failure(SUPPORT, "agent_error")
    assert registry.available(SUPPORT) is not None


@pytest.mark.unit
def test_a_failure_during_the_trial_reopens_immediately():
    clock = Clock()
    health = tracker(clock)
    for _ in range(3):
        health.record_failure(SUPPORT, "agent_timeout")
    clock.now += 31
    assert health.is_open(SUPPORT) is False
    health.record_failure(SUPPORT, "agent_timeout")
    assert health.is_open(SUPPORT) is True


@pytest.mark.unit
def test_a_success_resets_the_consecutive_failure_count():
    clock = Clock()
    health = tracker(clock)
    health.record_failure(SUPPORT, "agent_timeout")
    health.record_failure(SUPPORT, "agent_timeout")
    health.record_success(SUPPORT)
    health.record_failure(SUPPORT, "agent_timeout")
    health.record_failure(SUPPORT, "agent_timeout")
    assert health.is_open(SUPPORT) is False


@pytest.mark.unit
@pytest.mark.parametrize(
    "code",
    [
        "agent_timeout",
        "agent_unavailable",
        "agent_error",
        "agent_invalid_response",
        "internal_error",
    ],
)
def test_service_failure_codes_count(code):
    clock = Clock()
    health = tracker(clock)
    for _ in range(3):
        health.record_failure(SUPPORT, code)
    assert health.is_open(SUPPORT) is True


@pytest.mark.unit
@pytest.mark.parametrize(
    "code", ["deadline_exceeded", "response_blocked", "something_else"]
)
def test_budget_and_policy_codes_do_not_count_against_the_agent(code):
    """An exhausted budget or a blocked answer is not evidence the agent is down."""
    clock = Clock()
    health = tracker(clock)
    for _ in range(10):
        health.record_failure(SUPPORT, code)
    assert health.is_open(SUPPORT) is False


@pytest.mark.unit
def test_agents_are_isolated_from_each_other():
    clock = Clock()
    health = tracker(clock)
    for _ in range(3):
        health.record_failure("sales-agent", "agent_timeout")
    assert health.is_open("sales-agent") is True
    assert health.is_open(SUPPORT) is False


@pytest.mark.unit
def test_threshold_and_cooldown_are_validated():
    with pytest.raises(ValueError):
        AgentHealthTracker(failure_threshold=0, cooldown_seconds=30)
    with pytest.raises(ValueError):
        AgentHealthTracker(failure_threshold=3, cooldown_seconds=0)


@pytest.mark.unit
def test_snapshot_reports_the_last_error_code():
    clock = Clock()
    health = tracker(clock)
    health.record_failure(SUPPORT, "agent_timeout")
    assert health.snapshot(SUPPORT).last_error_code == "agent_timeout"
    health.record_success(SUPPORT)
    assert health.snapshot(SUPPORT).last_error_code is None


@pytest.mark.unit
def test_tracker_state_is_bounded_per_agent_id():
    """Unknown ids from a caller must not grow memory without limit."""
    health = AgentHealthTracker(failure_threshold=3, cooldown_seconds=30, max_agents=5)
    for i in range(50):
        health.record_failure(f"agent-{i:03d}", "agent_timeout")
    assert health.tracked_count() <= 5


def build(agent: AgentStub, clock: Clock, **settings_over):
    app = create_app(
        make_settings(**settings_over),
        agent_transport=httpx.MockTransport(agent),
        health_clock=clock,
    )
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://planner"
    )


@pytest.mark.unit
async def test_repeated_agent_failures_open_the_breaker_over_http_and_stop_calls():
    def boom(request, body):
        raise httpx.ReadTimeout("slow")

    agent, clock = AgentStub(handler=boom), Clock()
    client = build(agent, clock)
    for _ in range(3):
        failed = (await post_orchestrate(client)).json()
        assert failed["agent_response"]["error_code"] == "agent_timeout"
    assert len(agent.requests) == 3

    refused = (await post_orchestrate(client)).json()
    assert refused["plan_action"] == "refuse"
    assert refused["reason_code"] == "agent_unavailable"
    assert len(agent.requests) == 3  # the open breaker never reached the agent


@pytest.mark.unit
async def test_breaker_allows_a_trial_after_cooldown_and_recovers():
    failing = {"on": True}

    def flaky(request, body):
        if failing["on"]:
            raise httpx.ConnectError("refused")
        from tests.conftest import agent_response_json

        return httpx.Response(200, json=agent_response_json(body))

    agent, clock = AgentStub(handler=flaky), Clock()
    client = build(agent, clock)
    for _ in range(3):
        await post_orchestrate(client)
    failing["on"] = False
    assert (await post_orchestrate(client)).json()["reason_code"] == "agent_unavailable"
    clock.now += 31
    recovered = (await post_orchestrate(client)).json()
    assert recovered["agent_response"]["status"] == "completed"
    assert (await post_orchestrate(client)).json()["agent_response"][
        "status"
    ] == "completed"


@pytest.mark.unit
async def test_failure_threshold_and_cooldown_come_from_settings():
    def boom(request, body):
        raise httpx.ReadTimeout("slow")

    agent, clock = AgentStub(handler=boom), Clock()
    client = build(agent, clock, agent_failure_threshold=1, agent_cooldown_seconds=5)
    await post_orchestrate(client)
    assert (await post_orchestrate(client)).json()["reason_code"] == "agent_unavailable"
    clock.now += 6
    await post_orchestrate(client)
    assert len(agent.requests) == 2


@pytest.mark.unit
async def test_a_blocked_answer_does_not_trip_the_breaker():
    from tests.conftest import agent_response_json

    leak = "Traceback (most recent call last)"
    agent = AgentStub(
        handler=lambda r, b: httpx.Response(
            200, json=agent_response_json(b, answer=leak)
        )
    )
    client = build(agent, Clock())
    for _ in range(5):
        body = (await post_orchestrate(client, orchestrate_payload())).json()
        assert body["agent_response"]["escalation_reason"] == "response_blocked"
    assert len(agent.requests) == 5


@pytest.mark.unit
def test_breaker_settings_are_bounded():
    from pydantic import ValidationError

    for field, value in [
        ("agent_failure_threshold", 0),
        ("agent_failure_threshold", 11),
        ("agent_cooldown_seconds", 0),
        ("agent_cooldown_seconds", 601),
    ]:
        with pytest.raises(ValidationError):
            make_settings(**{field: value})
