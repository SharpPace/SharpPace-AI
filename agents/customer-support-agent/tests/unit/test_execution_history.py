"""Task 6.07 — execution history record: safe metadata, no secrets or content."""

from __future__ import annotations

import json
import logging

import pytest
from pydantic import ValidationError

from src.infrastructure.logging import JsonFormatter, configure_logging
from src.modules.agent.history import ExecutionRecord, build_execution_record


def _record(**over):
    kwargs = dict(
        execution_id="exec-1",
        organisation_id="org-1",
        agent_id="agent-1",
        agent_version=3,
        correlation_id="corr-1",
        status="succeeded",
        node_trace=["prepare"],
        input_tokens=1,
        output_tokens=1,
        model_id="m",
        error_category=None,
        duration_ms=1,
        escalated=False,
    )
    kwargs.update(over)
    return build_execution_record(**kwargs)


@pytest.mark.unit
def test_record_captures_safe_metadata():
    """The record carries ids, timings, status, token usage and error category."""
    rec = build_execution_record(
        execution_id="exec-1",
        organisation_id="org-1",
        agent_id="agent-1",
        agent_version=3,
        correlation_id="corr-1",
        status="succeeded",
        node_trace=["prepare", "generate", "validate", "decide_escalation"],
        input_tokens=12,
        output_tokens=7,
        model_id="us.anthropic.claude-sonnet-test-v1:0",
        error_category=None,
        duration_ms=42,
        escalated=False,
    )
    assert isinstance(rec, ExecutionRecord)
    assert rec.status == "succeeded"
    assert rec.input_tokens == 12
    assert rec.node_trace[1] == "generate"
    assert rec.duration_ms == 42


@pytest.mark.unit
@pytest.mark.security
def test_record_does_not_retain_message_content():
    """The record exposes no customer message / answer text and no credential fields."""
    rec = build_execution_record(
        execution_id="exec-1",
        organisation_id="org-1",
        agent_id="agent-1",
        agent_version=3,
        correlation_id="corr-1",
        status="succeeded",
        node_trace=["prepare", "generate"],
        input_tokens=12,
        output_tokens=7,
        model_id="m",
        error_category=None,
        duration_ms=10,
        escalated=False,
    )
    dumped = rec.model_dump()
    # No content-bearing field exists (checked by exact key name, so the safe
    # `answer_status` label does not trip the `answer` guard).
    banned_keys = {
        "message",
        "answer",
        "answer_text",
        "content",
        "prompt",
        "input_message",
    }
    assert not (banned_keys & set(dumped.keys()))
    # And no secret/credential material leaks into any value.
    serialised = str(dumped).lower()
    for banned in ("token=", "secret", "password", "authorization"):
        assert banned not in serialised, f"execution record leaked {banned!r}"


@pytest.mark.unit
@pytest.mark.security
def test_formatter_ignores_reserved_keys_in_extra_fields():
    """H4: extra fields cannot overwrite the log's level or message."""
    record = logging.LogRecord(
        "ai.execution", logging.INFO, __file__, 1, "agent_execution", None, None
    )
    record.extra_fields = {"level": "FAKE", "message": "fake", "status": "ok"}
    payload = json.loads(JsonFormatter().format(record))
    assert payload["level"] == "INFO"
    assert payload["message"] == "agent_execution"
    assert payload["status"] == "ok"


@pytest.mark.unit
def test_configure_logging_installs_one_json_handler():
    """H5: calling configure_logging twice leaves a single JSON handler."""
    configure_logging(False)
    configure_logging(False)
    handlers = [
        h
        for h in logging.getLogger().handlers
        if isinstance(getattr(h, "formatter", None), JsonFormatter)
    ]
    assert len(handlers) == 1


@pytest.mark.unit
@pytest.mark.security
def test_record_rejects_unknown_fields():
    """H6: an extra key (such as customer text) is rejected, not silently kept."""
    data = _record().model_dump()
    data["answer"] = "customer-facing text"
    with pytest.raises(ValidationError):
        ExecutionRecord.model_validate(data)


@pytest.mark.unit
@pytest.mark.security
def test_record_has_exactly_the_documented_keys():
    """H7: the record's keys are the documented set and nothing else."""
    assert set(_record().model_dump().keys()) == {
        "execution_id",
        "organisation_id",
        "agent_id",
        "agent_version",
        "correlation_id",
        "status",
        "escalated",
        "node_trace",
        "input_tokens",
        "output_tokens",
        "model_id",
        "error_category",
        "duration_ms",
        # Phase 7 safe metadata: counts and a status label, still no customer text.
        "retrieval_hit_count",
        "answer_status",
        "citation_count",
        # Task 8.06: a count only, never tool arguments or results.
        "tool_calls",
    }


@pytest.mark.unit
@pytest.mark.security
@pytest.mark.parametrize("field", ["input_tokens", "output_tokens"])
def test_negative_token_counts_are_rejected(field):
    """H8 (D-11): token counts cannot be negative."""
    with pytest.raises(ValidationError):
        _record(**{field: -1})


@pytest.mark.unit
@pytest.mark.security
def test_negative_duration_is_rejected():
    """H9 (D-11): duration cannot be negative."""
    with pytest.raises(ValidationError):
        _record(duration_ms=-1)


@pytest.mark.unit
@pytest.mark.security
def test_status_is_limited_to_the_three_response_values():
    """H10 (D-11): status is one of succeeded, escalated, failed."""
    for ok in ("succeeded", "escalated", "failed"):
        assert _record(status=ok).status == ok
    with pytest.raises(ValidationError):
        _record(status="whatever")
