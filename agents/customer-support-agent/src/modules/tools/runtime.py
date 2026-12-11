"""Per-turn tool budget and the runtime the graph's tool node uses (Task 8.06)."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

from src.modules.execution_context.schemas import ExecutionContext
from src.modules.tools.approval import ApprovalSink
from src.modules.tools.gateway import ToolGateway

# The wall-clock ceiling for all tool work in one turn (revised plan 3.3).
MAX_TOOL_DEADLINE_SECONDS = 15.0


@dataclass(frozen=True)
class ToolBudget:
    """Bounds on tool use for one turn. Enforced in code, never by the model."""

    max_calls: int
    max_rounds: int
    deadline_seconds: float

    def __post_init__(self) -> None:
        object.__setattr__(self, "max_calls", max(int(self.max_calls), 0))
        object.__setattr__(self, "max_rounds", max(int(self.max_rounds), 0))
        object.__setattr__(
            self,
            "deadline_seconds",
            min(max(float(self.deadline_seconds), 0.0), MAX_TOOL_DEADLINE_SECONDS),
        )


@dataclass
class ToolRuntime:
    """Everything the tool node needs. Identity comes from the signed context."""

    gateway: ToolGateway
    context: ExecutionContext
    budget: ToolBudget
    deadline_at: float = field(default=0.0)
    definitions: list[dict[str, Any]] = field(default_factory=list)
    approval_sink: ApprovalSink | None = None

    @classmethod
    def create(
        cls,
        gateway: ToolGateway,
        context: ExecutionContext,
        budget: ToolBudget,
        approval_sink: ApprovalSink | None = None,
    ) -> ToolRuntime:
        offered = (
            gateway.definitions_for(context.allowed_capabilities)
            if budget.max_calls > 0 and budget.max_rounds > 0
            else []
        )
        return cls(
            gateway=gateway,
            context=context,
            budget=budget,
            deadline_at=time.monotonic() + budget.deadline_seconds,
            definitions=offered,
            approval_sink=approval_sink,
        )

    def remaining_seconds(self) -> float:
        return self.deadline_at - time.monotonic()
