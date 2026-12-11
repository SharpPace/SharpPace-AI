"""Passive and probed health of each agent: a per-agent circuit breaker.

The breaker is fed by real delegation outcomes. Only failures that point at the agent
count; an exhausted budget or a blocked answer says nothing about its health. After
``failure_threshold`` consecutive failures the breaker opens for ``cooldown_seconds``.
Once the cooldown ends one trial call is allowed (half-open): a failure re-opens it at
once, a success closes it. State is in memory and bounded; it is per process by design,
since the planner is stateless and a restart starts every agent closed.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field

# Failure codes that count against an agent. ``deadline_exceeded`` and
# ``response_blocked`` are deliberately absent.
BREAKER_CODES = frozenset(
    {
        "agent_timeout",
        "agent_unavailable",
        "agent_error",
        "agent_invalid_response",
        "internal_error",
    }
)
DEFAULT_MAX_AGENTS = 32


@dataclass
class _AgentState:
    consecutive_failures: int = 0
    opened_at: float | None = None
    last_error_code: str | None = None
    last_checked_ms: int | None = None
    probe_state: str | None = None
    probe_effective: frozenset[str] | None = None


@dataclass(frozen=True)
class AgentHealthSnapshot:
    last_error_code: str | None
    last_checked_ms: int | None
    probe_state: str | None
    probe_effective: frozenset[str] | None
    breaker_open: bool


@dataclass
class AgentHealthTracker:
    failure_threshold: int = 3
    cooldown_seconds: float = 30
    clock: Callable[[], float] = time.monotonic
    max_agents: int = DEFAULT_MAX_AGENTS
    _states: dict[str, _AgentState] = field(
        default_factory=dict, init=False, repr=False
    )

    def __post_init__(self) -> None:
        if self.failure_threshold < 1:
            raise ValueError("failure_threshold must be at least 1")
        if self.cooldown_seconds <= 0:
            raise ValueError("cooldown_seconds must be positive")
        if self.max_agents < 1:
            raise ValueError("max_agents must be at least 1")

    def _state(self, agent_id: str) -> _AgentState:
        state = self._states.get(agent_id)
        if state is None:
            while len(self._states) >= self.max_agents:
                self._states.pop(next(iter(self._states)))  # oldest first
            state = self._states[agent_id] = _AgentState()
        return state

    def record_success(self, agent_id: str) -> None:
        state = self._state(agent_id)
        state.consecutive_failures = 0
        state.opened_at = None
        state.last_error_code = None

    def record_failure(self, agent_id: str, code: str) -> None:
        if code not in BREAKER_CODES:
            return
        state = self._state(agent_id)
        state.last_error_code = code
        state.consecutive_failures += 1
        if state.consecutive_failures >= self.failure_threshold:
            # Also the half-open case: the count is still at the threshold, so one
            # failed trial call re-opens immediately.
            state.opened_at = self.clock()

    def is_open(self, agent_id: str) -> bool:
        state = self._states.get(agent_id)
        if state is None or state.opened_at is None:
            return False
        return self.clock() - state.opened_at < self.cooldown_seconds

    def mark_checked(self, agent_id: str, checked_ms: int) -> None:
        self._state(agent_id).last_checked_ms = checked_ms

    def record_probe(
        self,
        agent_id: str,
        *,
        state: str,
        error_code: str | None,
        effective: frozenset[str] | None,
        checked_ms: int,
    ) -> None:
        current = self._state(agent_id)
        current.probe_state = state
        current.probe_effective = effective
        current.last_error_code = error_code
        current.last_checked_ms = checked_ms

    def snapshot(self, agent_id: str) -> AgentHealthSnapshot:
        state = self._states.get(agent_id) or _AgentState()
        return AgentHealthSnapshot(
            last_error_code=state.last_error_code,
            last_checked_ms=state.last_checked_ms,
            probe_state=state.probe_state,
            probe_effective=state.probe_effective,
            breaker_open=self.is_open(agent_id),
        )

    def tracked_count(self) -> int:
        return len(self._states)
