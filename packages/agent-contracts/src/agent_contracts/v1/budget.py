"""Execution budget that travels with a request and can only shrink."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class ExecutionBudget(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    max_delegation_depth: int = Field(ge=0, le=3, strict=True)
    remaining_llm_calls: int = Field(ge=0, le=50, strict=True)
    remaining_tool_calls: int = Field(ge=0, le=20, strict=True)
    max_tool_rounds: int = Field(ge=0, le=5, strict=True)
    deadline_epoch_ms: int = Field(gt=0, strict=True)

    def spend(self, *, llm_calls: int = 0, tool_calls: int = 0) -> ExecutionBudget:
        """Return a new, smaller budget. Never negative."""
        if llm_calls < 0 or tool_calls < 0:
            raise ValueError("spend amounts must not be negative")
        if llm_calls > self.remaining_llm_calls:
            raise ValueError("not enough LLM calls remaining")
        if tool_calls > self.remaining_tool_calls:
            raise ValueError("not enough tool calls remaining")
        return self.model_copy(
            update={
                "remaining_llm_calls": self.remaining_llm_calls - llm_calls,
                "remaining_tool_calls": self.remaining_tool_calls - tool_calls,
            }
        )
