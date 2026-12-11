"""Task 8.05 - tool gateway: validation, permission, timeout, retry, audit.

RED phase: ``src.modules.tools`` does not exist yet, so every test here fails at import.
The gateway lives outside the LLM: the model only proposes a ``ToolCall``.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import uuid

import pytest

from src.infrastructure.logging import JsonFormatter
from src.modules.tools.exceptions import ToolProviderError
from tests.tool_helpers import (
    CAPABILITY,
    EchoOutput,
    FakeTool,
    make_call,
    make_context,
    make_gateway,
)


@pytest.mark.unit
async def test_valid_call_returns_validated_output():
    tool = FakeTool()
    result = await make_gateway(tool).execute(make_call(), make_context())
    assert result.ok is True
    assert result.data == {"text": "hi"}
    assert result.error_code is None
    assert result.call_id == "call-1"
    assert tool.calls == 1


@pytest.mark.unit
async def test_handler_receives_the_trusted_context_not_model_input():
    context = make_context()
    tool = FakeTool()
    await make_gateway(tool).execute(make_call(), context)
    assert tool.seen_contexts == [context]


@pytest.mark.unit
async def test_unknown_tool_is_denied():
    result = await make_gateway().execute(make_call(name="echo"), make_context())
    assert result.ok is False
    assert result.error_code == "unknown_tool"
    assert result.record.outcome == "denied"


@pytest.mark.unit
async def test_missing_capability_is_denied_before_the_handler_runs():
    tool = FakeTool()
    result = await make_gateway(tool).execute(
        make_call(), make_context(capabilities=())
    )
    assert result.ok is False
    assert result.error_code == "permission_denied"
    assert result.record.outcome == "denied"
    assert tool.calls == 0


@pytest.mark.unit
@pytest.mark.parametrize(
    "arguments",
    [
        {},
        {"text": ""},
        {"text": "x" * 51},
        {"text": 5},
        {"text": "hi", "extra": "nope"},
    ],
)
async def test_invalid_input_never_reaches_the_handler(arguments):
    tool = FakeTool()
    result = await make_gateway(tool).execute(make_call(arguments), make_context())
    assert result.ok is False
    assert result.error_code == "invalid_input"
    assert result.record.outcome == "error"
    assert tool.calls == 0


@pytest.mark.unit
@pytest.mark.parametrize("key", ["organisation_id", "tenant_id", "user_id", "agent_id"])
async def test_model_cannot_supply_tenant_or_identity_arguments(key):
    tool = FakeTool()
    result = await make_gateway(tool).execute(
        make_call({"text": "hi", key: str(uuid.uuid4())}), make_context()
    )
    assert result.error_code == "invalid_input"
    assert tool.calls == 0


@pytest.mark.unit
async def test_invalid_input_message_does_not_echo_the_values():
    secret = "sk-live-" + "A" * 30
    result = await make_gateway(FakeTool()).execute(
        make_call({"text": 5, "token": secret}), make_context()
    )
    assert secret not in (result.error_message or "")
    assert secret not in result.model_dump_json()


@pytest.mark.unit
async def test_invalid_output_is_not_returned():
    async def bad(_args):
        return {"text": "ok", "leak": "internal"}

    result = await make_gateway(FakeTool(bad)).execute(make_call(), make_context())
    assert result.ok is False
    assert result.error_code == "invalid_output"
    assert result.data is None


@pytest.mark.unit
async def test_oversized_output_is_invalid_output():
    async def huge(_args):
        return EchoOutput(text="x" * 20_000)

    result = await make_gateway(FakeTool(huge)).execute(make_call(), make_context())
    assert result.ok is False
    assert result.error_code == "invalid_output"
    assert result.data is None


@pytest.mark.unit
async def test_wrong_output_type_is_invalid_output():
    async def bad(_args):
        return "just a string"

    result = await make_gateway(FakeTool(bad)).execute(make_call(), make_context())
    assert result.error_code == "invalid_output"


@pytest.mark.unit
async def test_timeout_cancels_the_handler():
    cancelled = asyncio.Event()

    async def slow(_args):
        try:
            await asyncio.sleep(5)
        except asyncio.CancelledError:
            cancelled.set()
            raise

    result = await make_gateway(FakeTool(slow, timeout_seconds=0.05)).execute(
        make_call(), make_context()
    )
    assert result.ok is False
    assert result.error_code == "timeout"
    assert result.record.outcome == "error"
    assert cancelled.is_set()


@pytest.mark.unit
async def test_retryable_provider_error_is_retried_then_succeeds():
    attempts = {"n": 0}

    async def flaky(args):
        attempts["n"] += 1
        if attempts["n"] < 2:
            raise ToolProviderError("upstream busy", retryable=True)
        return EchoOutput(text=args.text)

    result = await make_gateway(FakeTool(flaky, max_attempts=2)).execute(
        make_call(), make_context()
    )
    assert result.ok is True
    assert result.record.attempts == 2


@pytest.mark.unit
async def test_retries_stop_at_max_attempts():
    async def always(_args):
        raise ToolProviderError("upstream busy", retryable=True)

    tool = FakeTool(always, max_attempts=2)
    result = await make_gateway(tool).execute(make_call(), make_context())
    assert result.ok is False
    assert result.error_code == "provider_error"
    assert result.record.attempts == 2
    assert tool.calls == 2


@pytest.mark.unit
async def test_non_retryable_provider_error_is_not_retried():
    async def fatal(_args):
        raise ToolProviderError("bad credentials", retryable=False)

    tool = FakeTool(fatal, max_attempts=2)
    result = await make_gateway(tool).execute(make_call(), make_context())
    assert result.error_code == "provider_error"
    assert tool.calls == 1


@pytest.mark.unit
async def test_unexpected_exception_is_internal_error_with_generic_message():
    async def boom(_args):
        raise RuntimeError("db password is hunter2")

    result = await make_gateway(FakeTool(boom)).execute(make_call(), make_context())
    assert result.ok is False
    assert result.error_code == "internal_error"
    assert "hunter2" not in (result.error_message or "")
    assert "hunter2" not in result.model_dump_json()


@pytest.mark.unit
async def test_provider_error_message_is_not_passed_to_the_model():
    async def fatal(_args):
        raise ToolProviderError("Authorization: Bearer abc123", retryable=False)

    result = await make_gateway(FakeTool(fatal)).execute(make_call(), make_context())
    assert "abc123" not in result.model_dump_json()


@pytest.mark.unit
async def test_destructive_tool_is_blocked_even_with_the_capability():
    tool = FakeTool(
        name="cancel_order",
        required_capability="tools.cancel_order",
        risk="destructive",
    )
    result = await make_gateway(tool).execute(
        make_call(name="cancel_order"), make_context(("tools.cancel_order",))
    )
    assert result.ok is False
    assert result.error_code == "unsafe_operation"
    assert result.record.outcome == "denied"
    assert tool.calls == 0


@pytest.mark.unit
async def test_destructive_tool_is_blocked_before_the_capability_check():
    """Without the capability the answer is still unsafe_operation, no hint."""
    tool = FakeTool(
        name="cancel_order",
        required_capability="tools.cancel_order",
        risk="destructive",
    )
    result = await make_gateway(tool).execute(
        make_call(name="cancel_order"), make_context(capabilities=())
    )
    assert result.error_code == "unsafe_operation"
    assert tool.calls == 0


@pytest.mark.unit
async def test_write_tool_requires_approval_and_does_not_run():
    tool = FakeTool(
        name="refund_order", required_capability="tools.refund_order", risk="write"
    )
    result = await make_gateway(tool).execute(
        make_call(name="refund_order"), make_context(("tools.refund_order",))
    )
    assert result.ok is False
    assert result.error_code == "approval_required"
    assert result.record.outcome == "denied"
    assert tool.calls == 0


@pytest.mark.unit
async def test_write_tool_without_capability_is_permission_denied():
    tool = FakeTool(
        name="refund_order", required_capability="tools.refund_order", risk="write"
    )
    result = await make_gateway(tool).execute(
        make_call(name="refund_order"), make_context(capabilities=())
    )
    assert result.error_code == "permission_denied"
    assert tool.calls == 0


@pytest.mark.unit
async def test_audit_record_is_safe_metadata_only():
    context = make_context()
    result = await make_gateway(FakeTool()).execute(
        make_call({"text": "my secret order note"}), context
    )
    record = result.record
    expected_hash = hashlib.sha256(
        json.dumps(
            {"text": "my secret order note"}, sort_keys=True, separators=(",", ":")
        ).encode()
    ).hexdigest()
    assert record.tool_name == "echo"
    assert record.call_id == "call-1"
    assert record.organisation_id == str(context.organisation_id)
    assert record.agent_id == str(context.agent_id)
    assert record.correlation_id == "corr-1"
    assert record.outcome == "success"
    assert record.error_code is None
    assert record.risk == "read"
    assert record.attempts == 1
    assert record.duration_ms >= 0
    assert record.args_sha256 == expected_hash
    assert "my secret order note" not in record.model_dump_json()


@pytest.mark.unit
async def test_one_structured_log_event_per_call_without_content(caplog):
    caplog.set_level(logging.INFO, logger="ai.tools")
    await make_gateway(FakeTool()).execute(
        make_call({"text": "private text"}), make_context()
    )
    events = [r for r in caplog.records if r.name == "ai.tools"]
    assert len(events) == 1
    line = JsonFormatter().format(events[0])
    payload = json.loads(line)
    assert payload["message"] == "tool_call"
    assert payload["tool_name"] == "echo"
    assert payload["outcome"] == "success"
    assert "private text" not in line


@pytest.mark.unit
async def test_denied_and_failed_calls_are_also_audited(caplog):
    caplog.set_level(logging.INFO, logger="ai.tools")
    gateway = make_gateway(FakeTool())
    await gateway.execute(make_call(), make_context(capabilities=()))
    await gateway.execute(make_call({}, call_id="call-2"), make_context())
    outcomes = [
        r.extra_fields["outcome"] for r in caplog.records if r.name == "ai.tools"
    ]
    assert outcomes == ["denied", "error"]


@pytest.mark.unit
async def test_duplicate_call_id_in_one_execution_is_not_run_twice():
    tool = FakeTool()
    gateway = make_gateway(tool)
    context = make_context()
    first = await gateway.execute(make_call(), context)
    second = await gateway.execute(make_call(), context)
    assert tool.calls == 1
    assert second.data == first.data
    assert second.ok is True


@pytest.mark.unit
async def test_same_call_id_in_another_organisation_runs_again():
    tool = FakeTool()
    gateway = make_gateway(tool)
    await gateway.execute(make_call(), make_context())
    await gateway.execute(make_call(), make_context())
    assert tool.calls == 2


@pytest.mark.unit
async def test_capability_check_uses_signed_context_only():
    """Grants come only from context.allowed_capabilities."""
    tool = FakeTool()
    result = await make_gateway(tool).execute(
        make_call({"text": "hi", "allowed_capabilities": [CAPABILITY]}),
        make_context(capabilities=()),
    )
    assert result.error_code == "permission_denied"
    assert tool.calls == 0
