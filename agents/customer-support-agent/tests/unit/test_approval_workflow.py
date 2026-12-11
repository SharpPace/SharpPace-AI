"""Task 8.10 - human approval and escalation for write / out-of-scope operations."""

from __future__ import annotations

import json
import re
import uuid

import pytest

from src.modules.agent.service import run_agent_turn
from src.modules.llm.provider import LLMResult, ToolUse
from src.modules.tools.approval import ApprovalReceipt, ApprovalRequest
from src.modules.tools.runtime import ToolBudget
from tests.hop2 import make_settings
from tests.tool_helpers import CAPABILITY, FakeTool, make_context, make_gateway
from tests.unit.test_tool_node import ScriptedProvider, _answer

REFUND_CAPABILITY = "tools.issue_refund"
DELETE_CAPABILITY = "tools.delete_account"
SECRET = "ARG-SECRET-4111-1111"


class FakeApprovalSink:
    def __init__(self, error=None, receipt=None):
        self.error = error
        self.receipt = receipt
        self.requests: list[ApprovalRequest] = []

    async def submit(self, request: ApprovalRequest) -> ApprovalReceipt:
        self.requests.append(request)
        if self.error is not None:
            raise self.error
        if self.receipt is not None:
            return self.receipt(request)
        return ApprovalReceipt(
            request_id="APR-1",
            organisation_id=request.organisation_id,
            status="pending",
        )


def _tool_round(*uses: ToolUse, text="") -> LLMResult:
    return LLMResult(
        text=text,
        input_tokens=1,
        output_tokens=1,
        model_id="m",
        stop_reason="tool_use",
        tool_uses=tuple(uses),
    )


def _refund(call_id="r1", text=SECRET) -> ToolUse:
    return ToolUse(call_id, "refund", {"text": text})


def _read(call_id="e1") -> ToolUse:
    return ToolUse(call_id, "echo", {"text": "hi"})


class Setup:
    def __init__(self, *, sink=None, conversation=True, extra_tools=()):
        self.read = FakeTool()
        self.write = FakeTool(
            name="refund",
            risk="write",
            required_capability=REFUND_CAPABILITY,
        )
        self.destructive = FakeTool(
            name="wipe",
            risk="destructive",
            required_capability=DELETE_CAPABILITY,
        )
        self.gateway = make_gateway(
            self.read, self.write, self.destructive, *extra_tools
        )
        self.sink = sink
        self.org = uuid.uuid4()
        self.conversation = uuid.uuid4() if conversation else None
        self.context = make_context(
            (CAPABILITY, REFUND_CAPABILITY, DELETE_CAPABILITY),
            organisation_id=self.org,
            conversation_id=self.conversation,
        )

    async def run(self, provider, message="Please refund my order"):
        return await run_agent_turn(
            context=self.context,
            input_message=message,
            provider=provider,
            settings=make_settings(graph_max_generation_attempts=2),
            tool_gateway=self.gateway,
            tool_budget=ToolBudget(max_calls=4, max_rounds=2, deadline_seconds=15),
            approval_sink=self.sink,
        )


@pytest.mark.unit
def test_the_gateway_reports_the_risk_of_a_registered_tool_only():
    setup = Setup()
    assert setup.gateway.risk_of("echo") == "read"
    assert setup.gateway.risk_of("refund") == "write"
    assert setup.gateway.risk_of("wipe") == "destructive"
    assert setup.gateway.risk_of("nope") is None


@pytest.mark.unit
@pytest.mark.security
async def test_write_tools_are_never_offered_to_the_model_even_when_granted():
    setup = Setup()
    provider = ScriptedProvider([_answer()])
    await setup.run(provider)
    assert [t["name"] for t in provider.calls[0]["tools"]] == ["echo"]


@pytest.mark.unit
@pytest.mark.security
async def test_a_proposed_write_call_escalates_to_a_human_and_never_runs():
    setup = Setup(sink=FakeApprovalSink())
    provider = ScriptedProvider([_tool_round(_refund()), _answer("unreachable")])
    response, _ = await setup.run(provider)
    assert setup.write.calls == 0
    assert response.status == "escalated"
    assert response.output.escalate is True
    assert response.output.escalation_reason == "unauthorised"
    assert len(provider.calls) == 1  # the loop stops: the model is not asked again
    assert response.history.error_category == "approval_required"
    assert response.history.tool_calls == 0
    assert response.history.node_trace[-1] == "tools"


@pytest.mark.unit
@pytest.mark.security
async def test_a_proposed_destructive_call_is_banned_and_escalated():
    setup = Setup(sink=FakeApprovalSink())
    use = ToolUse("w1", "wipe", {"text": "everything"})
    response, _ = await setup.run(ScriptedProvider([_tool_round(use)]))
    assert setup.destructive.calls == 0
    assert response.status == "escalated"
    assert response.history.error_category == "unsafe_operation"
    assert setup.sink.requests[0].reason == "unsafe_operation"


@pytest.mark.unit
@pytest.mark.security
async def test_a_mixed_round_runs_nothing_at_all():
    setup = Setup(sink=FakeApprovalSink())
    provider = ScriptedProvider([_tool_round(_read(), _refund())])
    response, _ = await setup.run(provider)
    assert setup.read.calls == 0 and setup.write.calls == 0
    assert response.status == "escalated"
    assert response.history.tool_calls == 0


@pytest.mark.unit
@pytest.mark.security
async def test_the_customer_message_is_fixed_and_never_claims_the_action_happened():
    setup = Setup(sink=FakeApprovalSink())
    lie = "Great news, your refund has been processed and approved!"
    provider = ScriptedProvider([_tool_round(_refund(), text=lie)])
    response, _ = await setup.run(provider)
    message = response.output.message.lower()
    assert "refund has been processed" not in message
    assert "approved" not in message
    assert "human" in message
    assert re.search(r"not (yet )?been reviewed|hasn't been reviewed", message)


@pytest.mark.unit
@pytest.mark.security
async def test_the_approval_request_holds_safe_metadata_and_no_arguments():
    sink = FakeApprovalSink()
    setup = Setup(sink=sink)
    await setup.run(ScriptedProvider([_tool_round(_refund(call_id="r9"))]))
    request = sink.requests[0]
    assert request.tool_name == "refund"
    assert request.risk == "write"
    assert request.reason == "approval_required"
    assert request.organisation_id == setup.org
    assert request.conversation_id == setup.conversation
    assert request.correlation_id == "corr-1"
    assert request.call_id == "r9"
    assert re.fullmatch(r"[0-9a-f]{64}", request.args_sha256)
    assert SECRET not in request.model_dump_json()


@pytest.mark.unit
@pytest.mark.security
async def test_the_scope_of_a_request_comes_from_the_signed_context_not_the_model():
    sink = FakeApprovalSink()
    setup = Setup(sink=sink)
    forged = ToolUse(
        "r1",
        "refund",
        {"text": "x", "organisation_id": str(uuid.uuid4())},
    )
    await setup.run(ScriptedProvider([_tool_round(forged)]))
    assert sink.requests[0].organisation_id == setup.org


@pytest.mark.unit
async def test_a_failing_sink_never_loses_the_escalation_or_leaks_its_error():
    sink = FakeApprovalSink(error=RuntimeError("db password=hunter2 down"))
    setup = Setup(sink=sink)
    response, _ = await setup.run(ScriptedProvider([_tool_round(_refund())]))
    assert response.status == "escalated"
    assert "hunter2" not in json.dumps(response.model_dump(mode="json"))


@pytest.mark.unit
@pytest.mark.security
async def test_a_receipt_for_another_organisation_is_discarded_but_still_escalates():
    sink = FakeApprovalSink(
        receipt=lambda r: ApprovalReceipt(
            request_id="APR-9", organisation_id=uuid.uuid4(), status="pending"
        )
    )
    setup = Setup(sink=sink)
    response, _ = await setup.run(ScriptedProvider([_tool_round(_refund())]))
    assert response.status == "escalated"


@pytest.mark.unit
async def test_without_a_sink_the_turn_still_escalates():
    setup = Setup(sink=None)
    response, _ = await setup.run(ScriptedProvider([_tool_round(_refund())]))
    assert response.status == "escalated"
    assert setup.write.calls == 0


@pytest.mark.unit
async def test_a_conversation_less_request_is_still_recorded_and_escalated():
    sink = FakeApprovalSink()
    setup = Setup(sink=sink, conversation=False)
    response, _ = await setup.run(ScriptedProvider([_tool_round(_refund())]))
    assert response.status == "escalated"
    assert sink.requests[0].conversation_id is None


@pytest.mark.unit
@pytest.mark.security
async def test_ordinary_denials_still_go_back_to_the_model_without_escalating():
    # Unknown or ungranted read tools are not approval cases: behaviour from 8.06.
    setup = Setup(sink=FakeApprovalSink())
    use = ToolUse("u1", "does_not_exist", {"text": "x"})
    response, _ = await setup.run(
        ScriptedProvider([_tool_round(use), _answer("Sorry.")])
    )
    assert response.status == "succeeded"
    assert setup.sink.requests == []


@pytest.mark.unit
async def test_a_hop2_invoke_escalates_with_the_unauthorised_reason():
    from tests.hop2 import (
        INVOKE_PATH,
        agent_request,
        build_app,
        client_for,
        hop2_headers,
    )

    setup = Setup()
    sink = FakeApprovalSink()
    app = build_app(make_settings(), ScriptedProvider([_tool_round(_refund())]))
    app.state.tool_gateway = setup.gateway
    app.state.approval_sink = sink
    request = agent_request()
    request["context"]["allowed_capabilities"] += [CAPABILITY, REFUND_CAPABILITY]
    body = json.dumps(request).encode()
    response = await client_for(app).post(
        INVOKE_PATH, content=body, headers=hop2_headers(body)
    )
    data = response.json()
    assert response.status_code == 200
    assert data["status"] == "escalated"
    assert data["escalation_required"] is True
    assert data["escalation_reason"] == "unauthorised"
    assert "human" in data["answer"].lower()
    assert len(sink.requests) == 1
    assert setup.write.calls == 0


@pytest.mark.unit
def test_no_approval_sink_is_configured_in_the_default_app():
    from src.main import create_app

    app = create_app(settings=make_settings())
    assert getattr(app.state, "approval_sink", None) is None
