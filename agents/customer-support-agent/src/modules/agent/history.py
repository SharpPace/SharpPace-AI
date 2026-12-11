"""Execution history record (Tasks 6.07, 7.06/7.08): safe metadata only.

The record stores identifiers, timings, status, token usage, an error category,
and Phase 7 retrieval counts plus a grounding status label. It never stores the
customer message, the answer text, secrets or credentials. It is emitted to the
structured log and returned to Django.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ExecutionStatus = Literal["succeeded", "escalated", "failed"]


class ExecutionRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    execution_id: str
    organisation_id: str
    agent_id: str
    agent_version: int | None
    correlation_id: str
    status: ExecutionStatus
    escalated: bool
    node_trace: list[str]
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    model_id: str
    error_category: str | None
    duration_ms: int = Field(ge=0)
    # Phase 7: counts and a status label only — still no customer text (6.07 rule).
    retrieval_hit_count: int = Field(default=0, ge=0)
    answer_status: str = "no_source"
    citation_count: int = Field(default=0, ge=0)
    tool_calls: int = Field(default=0, ge=0)


def build_execution_record(
    *,
    execution_id: str,
    organisation_id: str,
    agent_id: str,
    agent_version: int | None,
    correlation_id: str,
    status: ExecutionStatus,
    node_trace: list[str],
    input_tokens: int,
    output_tokens: int,
    model_id: str,
    error_category: str | None,
    duration_ms: int,
    escalated: bool,
    retrieval_hit_count: int = 0,
    answer_status: str = "no_source",
    citation_count: int = 0,
    tool_calls: int = 0,
) -> ExecutionRecord:
    return ExecutionRecord(
        execution_id=execution_id,
        organisation_id=organisation_id,
        agent_id=agent_id,
        agent_version=agent_version,
        correlation_id=correlation_id,
        status=status,
        escalated=escalated,
        node_trace=node_trace,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        model_id=model_id,
        error_category=error_category,
        duration_ms=duration_ms,
        retrieval_hit_count=retrieval_hit_count,
        answer_status=answer_status,
        citation_count=citation_count,
        tool_calls=tool_calls,
    )
