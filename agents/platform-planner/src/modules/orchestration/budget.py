"""Execution budget creation and deadline arithmetic."""

from __future__ import annotations

from agent_contracts.v1 import ExecutionBudget

from src.infrastructure.config import Settings


def new_budget(settings: Settings, *, now_ms: int) -> ExecutionBudget:
    return ExecutionBudget(
        max_delegation_depth=settings.max_delegation_depth,
        remaining_llm_calls=settings.agent_llm_calls,
        remaining_tool_calls=settings.agent_tool_calls,
        max_tool_rounds=settings.agent_tool_rounds,
        deadline_epoch_ms=now_ms + int(settings.agent_deadline_seconds * 1000),
    )


def delegated(budget: ExecutionBudget) -> ExecutionBudget:
    """The child's budget: one less delegation level, everything else the same."""
    if budget.max_delegation_depth < 1:
        raise ValueError("no delegation depth remaining")
    return budget.model_copy(
        update={"max_delegation_depth": budget.max_delegation_depth - 1}
    )


def seconds_remaining(budget: ExecutionBudget, *, now_ms: int) -> float:
    return max(0.0, (budget.deadline_epoch_ms - now_ms) / 1000)
