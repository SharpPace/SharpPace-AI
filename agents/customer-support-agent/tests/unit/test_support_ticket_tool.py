"""Task 8.08 - internal_write create_support_ticket, scoped to org + conversation."""

from __future__ import annotations

import itertools
import json
import uuid

import pytest

from src.modules.agent.service import run_agent_turn
from src.modules.agent_runtime.descriptor import DECLARED_CAPABILITIES
from src.modules.llm.provider import LLMResult, ToolUse
from src.modules.tools.exceptions import ToolProviderError
from src.modules.tools.registry import ToolRegistry
from src.modules.tools.runtime import ToolBudget
from src.modules.tools.support_ticket import (
    TICKET_CAPABILITY,
    CreateSupportTicketTool,
    TicketRef,
)
from tests.hop2 import make_settings
from tests.tool_helpers import make_call, make_context, make_gateway
from tests.unit.test_tool_node import ScriptedProvider, _answer

NAME = "create_support_ticket"
_ids = itertools.count(1)


class FakeSink:
    """Create-or-return-existing, as the contract requires of a real sink."""

    def __init__(self, error=None, override=None):
        self.error = error
        self.override = (
            override  # callable(organisation_id, conversation_id) -> TicketRef
        )
        self.calls: list[dict] = []
        self.open: dict[tuple, TicketRef] = {}

    async def create_if_none_open(
        self,
        *,
        organisation_id,
        conversation_id,
        category,
        priority,
        summary,
        correlation_id,
    ):
        self.calls.append(
            {
                "organisation_id": organisation_id,
                "conversation_id": conversation_id,
                "category": category,
                "priority": priority,
                "summary": summary,
                "correlation_id": correlation_id,
            }
        )
        if self.error is not None:
            raise self.error
        if self.override is not None:
            return self.override(organisation_id, conversation_id), True
        key = (organisation_id, conversation_id)
        if key in self.open:
            return self.open[key], False
        ref = TicketRef(
            ticket_id=f"TCK-{next(_ids)}",
            organisation_id=organisation_id,
            conversation_id=conversation_id,
            status="open",
        )
        self.open[key] = ref
        return ref, True


def _setup(sink=None, *, capabilities=(TICKET_CAPABILITY,), conversation=True):
    sink = sink or FakeSink()
    org = uuid.uuid4()
    conversation_id = uuid.uuid4() if conversation else None
    context = make_context(
        capabilities, organisation_id=org, conversation_id=conversation_id
    )
    gateway = make_gateway(CreateSupportTicketTool(sink))
    return sink, org, conversation_id, context, gateway


def _args(**over):
    values = {
        "category": "delivery",
        "priority": "normal",
        "summary": "Customer says the parcel has not arrived after 10 days.",
    }
    values.update(over)
    return values


async def _call(gateway, context, arguments):
    call = make_call(arguments, name=NAME, call_id=f"t{next(_ids)}")
    return await gateway.execute(call, context)


@pytest.mark.unit
def test_spec_is_a_single_attempt_internal_write_on_the_declared_capability():
    spec = CreateSupportTicketTool(FakeSink()).spec
    assert spec.name == NAME
    assert spec.risk == "internal_write"
    assert (
        spec.required_capability == TICKET_CAPABILITY == "tools.create_support_ticket"
    )
    assert spec.max_attempts == 1
    assert spec.integration_type is None
    assert 3 <= spec.timeout_seconds <= 5
    ToolRegistry(declared_capabilities=DECLARED_CAPABILITIES).register(
        CreateSupportTicketTool(FakeSink())
    )


@pytest.mark.unit
def test_an_internal_write_tool_is_offered_to_the_model_only_when_granted():
    gateway = make_gateway(CreateSupportTicketTool(FakeSink()))
    assert [d["name"] for d in gateway.definitions_for([TICKET_CAPABILITY])] == [NAME]
    assert gateway.definitions_for(["knowledge.view"]) == []


@pytest.mark.unit
async def test_a_ticket_is_created_for_the_signed_organisation_and_conversation():
    sink, org, conversation, context, gateway = _setup()
    result = await _call(gateway, context, _args())
    assert result.ok is True
    assert result.data["created"] is True
    assert result.data["status"] == "open"
    assert result.data["ticket_id"].startswith("TCK-")
    call = sink.calls[0]
    assert call["organisation_id"] == org
    assert call["conversation_id"] == conversation
    assert call["category"] == "delivery" and call["priority"] == "normal"
    assert call["correlation_id"] == "corr-1"


@pytest.mark.unit
@pytest.mark.security
async def test_the_result_says_no_human_has_acted_yet():
    _, _, _, context, gateway = _setup()
    result = await _call(gateway, context, _args())
    assert result.data["human_review"] == "pending"
    assert "resolved" not in json.dumps(result.data).lower()


@pytest.mark.unit
@pytest.mark.security
async def test_a_second_request_in_the_same_conversation_returns_the_open_ticket():
    sink, _, _, context, gateway = _setup()
    first = await _call(gateway, context, _args())
    second = await _call(gateway, context, _args(summary="Same problem again."))
    assert second.ok is True
    assert second.data["created"] is False
    assert second.data["ticket_id"] == first.data["ticket_id"]
    assert len(sink.open) == 1


@pytest.mark.unit
@pytest.mark.security
async def test_conversations_and_organisations_never_share_an_open_ticket():
    sink = FakeSink()
    _, _, _, ctx_a, gateway = _setup(sink)
    _, _, _, ctx_b, _ = _setup(sink)  # other org and conversation, same sink
    a = await _call(gateway, ctx_a, _args())
    b = await _call(gateway, ctx_b, _args())
    assert a.data["ticket_id"] != b.data["ticket_id"]
    assert b.data["created"] is True


@pytest.mark.unit
@pytest.mark.security
async def test_a_call_without_a_conversation_is_refused_before_the_sink():
    sink, _, _, context, gateway = _setup(conversation=False)
    result = await _call(gateway, context, _args())
    assert (result.ok, result.error_code) == (False, "permission_denied")
    assert sink.calls == []


@pytest.mark.unit
@pytest.mark.security
async def test_the_tool_itself_also_refuses_a_missing_conversation():
    # Defence in depth: the tool does not rely on the gateway having checked.
    from src.modules.tools.exceptions import ToolValidationError
    from src.modules.tools.support_ticket import TicketRequest

    sink, _, _, context, _ = _setup(conversation=False)
    with pytest.raises(ToolValidationError) as excinfo:
        await CreateSupportTicketTool(sink).run(context, TicketRequest(**_args()))
    assert excinfo.value.code == "invalid_context"
    assert sink.calls == []


@pytest.mark.unit
@pytest.mark.security
async def test_without_the_capability_nothing_is_created():
    sink, _, _, context, gateway = _setup(capabilities=("knowledge.view",))
    result = await _call(gateway, context, _args())
    assert (result.ok, result.error_code) == (False, "permission_denied")
    assert sink.calls == []


@pytest.mark.unit
@pytest.mark.security
@pytest.mark.parametrize(
    "arguments",
    [
        {},
        _args(category="refund"),
        _args(category=""),
        _args(priority="urgent"),
        _args(priority="critical"),
        _args(summary=""),
        _args(summary="   \n\t "),
        _args(summary="x" * 501),
        _args(summary=5),
        {**_args(), "organisation_id": str(uuid.uuid4())},
        {**_args(), "conversation_id": str(uuid.uuid4())},
        {**_args(), "status": "closed"},
        {**_args(), "assignee": "staff-1"},
    ],
)
async def test_invalid_or_smuggled_arguments_never_reach_the_sink(arguments):
    sink, _, _, context, gateway = _setup()
    result = await _call(gateway, context, arguments)
    assert (result.ok, result.error_code) == (False, "invalid_input")
    assert sink.calls == []


@pytest.mark.unit
async def test_priority_defaults_to_normal():
    sink, _, _, context, gateway = _setup()
    arguments = _args()
    del arguments["priority"]
    result = await _call(gateway, context, arguments)
    assert result.ok is True
    assert sink.calls[0]["priority"] == "normal"


@pytest.mark.unit
@pytest.mark.security
async def test_the_summary_is_collapsed_to_one_clean_line_before_storage():
    sink, _, _, context, gateway = _setup()
    messy = "  Parcel\nnot   arrived\x00 \x07 and \t late  "
    await _call(gateway, context, _args(summary=messy))
    stored = sink.calls[0]["summary"]
    assert stored == "Parcel not arrived and late"


@pytest.mark.unit
@pytest.mark.security
async def test_a_foreign_ticket_from_the_sink_is_refused():
    sink = FakeSink(
        override=lambda org, conv: TicketRef(
            ticket_id="TCK-X",
            organisation_id=uuid.uuid4(),
            conversation_id=conv,
            status="open",
        )
    )
    _, _, _, context, gateway = _setup(sink)
    result = await _call(gateway, context, _args())
    assert (result.ok, result.error_code) == (False, "tenant_mismatch")
    assert result.data is None


@pytest.mark.unit
@pytest.mark.security
async def test_a_ticket_for_another_conversation_is_refused():
    sink = FakeSink(
        override=lambda org, conv: TicketRef(
            ticket_id="TCK-X",
            organisation_id=org,
            conversation_id=uuid.uuid4(),
            status="open",
        )
    )
    _, _, _, context, gateway = _setup(sink)
    result = await _call(gateway, context, _args())
    assert (result.ok, result.error_code) == (False, "tenant_mismatch")


@pytest.mark.unit
@pytest.mark.security
@pytest.mark.parametrize("ticket_id", ["", "has space", "a" * 65, "<b>x</b>", "x;DROP"])
async def test_a_malformed_ticket_id_from_the_sink_is_an_invalid_output(ticket_id):
    sink = FakeSink(
        override=lambda org, conv: TicketRef(
            ticket_id=ticket_id,
            organisation_id=org,
            conversation_id=conv,
            status="open",
        )
    )
    _, _, _, context, gateway = _setup(sink)
    result = await _call(gateway, context, _args())
    assert (result.ok, result.error_code) == (False, "invalid_output")


@pytest.mark.unit
@pytest.mark.security
async def test_a_non_open_ticket_from_the_sink_is_an_invalid_output():
    sink = FakeSink(
        override=lambda org, conv: TicketRef(
            ticket_id="TCK-9",
            organisation_id=org,
            conversation_id=conv,
            status="closed",
        )
    )
    _, _, _, context, gateway = _setup(sink)
    result = await _call(gateway, context, _args())
    assert (result.ok, result.error_code) == (False, "invalid_output")


@pytest.mark.unit
@pytest.mark.security
async def test_a_write_is_never_retried_even_for_a_retryable_error():
    sink = FakeSink(error=ToolProviderError("down", retryable=True))
    _, _, _, context, gateway = _setup(sink)
    result = await _call(gateway, context, _args())
    assert (result.ok, result.error_code) == (False, "provider_error")
    assert len(sink.calls) == 1


@pytest.mark.unit
@pytest.mark.security
async def test_a_sink_error_message_never_reaches_the_result():
    sink = FakeSink(error=RuntimeError("db password=hunter2 at 10.0.0.5"))
    _, _, _, context, gateway = _setup(sink)
    result = await _call(gateway, context, _args())
    assert result.ok is False
    assert "hunter2" not in result.model_dump_json()


@pytest.mark.unit
@pytest.mark.security
async def test_the_audit_record_holds_no_summary_text():
    _, _, _, context, gateway = _setup()
    secret = "my card number is 4111111111111111"
    result = await _call(gateway, context, _args(summary=secret))
    assert "4111" not in result.record.model_dump_json()


@pytest.mark.unit
async def test_the_model_can_open_one_ticket_through_a_full_turn():
    sink = FakeSink()
    org = uuid.uuid4()
    conversation = uuid.uuid4()
    context = make_context(
        (TICKET_CAPABILITY,), organisation_id=org, conversation_id=conversation
    )
    gateway = make_gateway(CreateSupportTicketTool(sink))
    use_one = ToolUse("a", NAME, _args())
    use_two = ToolUse("b", NAME, _args(summary="Again."))
    tool_round = lambda use: LLMResult(  # noqa: E731
        text="",
        input_tokens=1,
        output_tokens=1,
        model_id="m",
        stop_reason="tool_use",
        tool_uses=(use,),
    )
    provider = ScriptedProvider(
        [tool_round(use_one), tool_round(use_two), _answer("I've logged a ticket.")]
    )
    response, _ = await run_agent_turn(
        context=context,
        input_message="My parcel never came, please escalate",
        provider=provider,
        settings=make_settings(graph_max_generation_attempts=2),
        tool_gateway=gateway,
        tool_budget=ToolBudget(max_calls=4, max_rounds=2, deadline_seconds=15),
    )
    assert response.status == "succeeded"
    assert len(sink.open) == 1
    assert response.history.tool_calls == 2
    second_block = provider.calls[2]["messages"][-1].tool_results[0]
    assert "false" in second_block.text.lower()  # created: false on the second call


@pytest.mark.unit
def test_no_ticket_sink_is_configured_in_the_default_app():
    from src.main import create_app

    app = create_app(settings=make_settings())
    assert NAME not in app.state.tool_registry.names()
