"""Task 8.07 - read-only get_order_status with server-side two-factor verification."""

from __future__ import annotations

import datetime
import itertools
import json
import uuid

import pytest

from src.modules.agent_runtime.descriptor import DECLARED_CAPABILITIES
from src.modules.tools.exceptions import ToolProviderError
from src.modules.tools.order_status import (
    MAX_VERIFICATION_FAILURES,
    ORDER_CAPABILITY,
    GetOrderStatusTool,
    OrderRecord,
    VerificationLimiter,
)
from src.modules.tools.product_information import INTEGRATION_TYPE
from src.modules.tools.registry import ToolRegistry
from src.modules.tools.validator import ToolValidator
from tests.tool_helpers import (
    FakeResolver,
    make_binding,
    make_call,
    make_context,
    make_gateway,
)

NAME = "get_order_status"
EMAIL = "Jane.Doe@Example.com"
POSTCODE = "SW1A 1AA"
_ids = itertools.count(1)


def _record(org, **over) -> OrderRecord:
    values = dict(
        organisation_id=org,
        order_number="1001",
        customer_email=EMAIL,
        postcode=POSTCODE,
        status="shipped",
        placed_on=datetime.date(2026, 12, 1),
        shipped_on=datetime.date(2026, 12, 3),
        carrier="Royal Mail",
        tracking_number="RM123456789GB",
        estimated_delivery=datetime.date(2026, 12, 6),
        item_count=2,
    )
    values.update(over)
    return OrderRecord(**values)


class FakeOrderSource:
    def __init__(self, records=None, error=None):
        self.records = records  # callable(binding, order_number) | None
        self.error = error
        self.calls: list[dict] = []

    async def lookup(self, *, binding, order_number):
        self.calls.append({"binding": binding, "order_number": order_number})
        if self.error is not None:
            raise self.error
        return self.records(binding, order_number) if self.records else None


def _default_records(**over):
    def records(binding, order_number):
        if order_number == "1001":
            return _record(binding.organisation_id, **over)
        return None

    return records


class Env:
    def __init__(
        self,
        source,
        *,
        capabilities=(ORDER_CAPABILITY,),
        conversation=True,
        binding_over=None,
        limiter=None,
        org=None,
    ):
        self.org = org or uuid.uuid4()
        self.conversation = uuid.uuid4() if conversation else None
        self.source = source
        self.limiter = limiter or VerificationLimiter()
        binding = make_binding(
            self.org, integration_type=INTEGRATION_TYPE, **(binding_over or {})
        )
        self.resolver = FakeResolver(binding=binding)
        self.gateway = make_gateway(
            GetOrderStatusTool(source, limiter=self.limiter),
            validator=ToolValidator(self.resolver),
        )
        self.context = make_context(
            capabilities, organisation_id=self.org, conversation_id=self.conversation
        )

    async def call(self, arguments, **ctx_over):
        context = self.context
        call = make_call(arguments, name=NAME, call_id=f"c{next(_ids)}")
        return await self.gateway.execute(call, context)


def _env(**kw):
    source = FakeOrderSource(_default_records())
    return Env(source, **kw)


UNKNOWN = {"found": False, "order": None}


@pytest.mark.unit
def test_spec_is_a_bounded_read_tool_on_the_declared_capability():
    spec = GetOrderStatusTool(FakeOrderSource()).spec
    assert spec.name == NAME
    assert spec.risk == "read"
    assert spec.required_capability == ORDER_CAPABILITY == "tools.get_order_status"
    assert spec.integration_type == INTEGRATION_TYPE
    assert 3 <= spec.timeout_seconds <= 5
    assert spec.max_attempts <= 2
    ToolRegistry(declared_capabilities=DECLARED_CAPABILITIES).register(
        GetOrderStatusTool(FakeOrderSource())
    )


@pytest.mark.unit
async def test_a_matching_email_returns_minimised_fulfilment_data():
    env = _env()
    result = await env.call({"order_number": "1001", "email": "jane.doe@example.com"})
    assert result.ok is True
    assert result.data == {
        "found": True,
        "order": {
            "order_number": "1001",
            "status": "shipped",
            "placed_on": "2026-12-01",
            "shipped_on": "2026-12-03",
            "carrier": "Royal Mail",
            "tracking_number": "RM123456789GB",
            "estimated_delivery": "2026-12-06",
            "item_count": 2,
        },
    }


@pytest.mark.unit
@pytest.mark.security
async def test_the_output_never_contains_the_verification_factors():
    env = _env()
    result = await env.call({"order_number": "1001", "email": EMAIL})
    # What the model sees: data and error fields (the audit record is separate).
    dumped = json.dumps(result.model_dump(mode="json", exclude={"record"})).lower()
    assert "example.com" not in dumped
    assert "sw1a" not in dumped
    assert str(env.org) not in dumped


@pytest.mark.unit
@pytest.mark.parametrize("postcode", ["sw1a 1aa", "SW1A1AA", " sw1a1aa ", "Sw1A  1Aa"])
async def test_a_postcode_matches_ignoring_case_and_spacing(postcode):
    env = _env()
    result = await env.call({"order_number": "1001", "postcode": postcode})
    assert result.ok is True and result.data["found"] is True


@pytest.mark.unit
@pytest.mark.security
@pytest.mark.parametrize(
    "arguments",
    [
        {"order_number": "1001", "email": "someone.else@example.com"},
        {"order_number": "1001", "postcode": "EC1A 1BB"},
        {"order_number": "9999", "email": EMAIL},
    ],
)
async def test_wrong_factor_and_unknown_order_give_one_identical_answer(arguments):
    env = _env()
    result = await env.call(arguments)
    assert result.ok is True
    assert result.data == UNKNOWN


@pytest.mark.unit
@pytest.mark.security
async def test_a_status_outside_the_fixed_set_is_an_invalid_output():
    env = Env(FakeOrderSource(_default_records(status="exploded")))
    result = await env.call({"order_number": "1001", "email": EMAIL})
    assert (result.ok, result.error_code) == (False, "invalid_output")


@pytest.mark.unit
@pytest.mark.security
async def test_a_record_from_another_organisation_is_refused_even_if_factors_match():
    env = Env(FakeOrderSource(lambda b, n: _record(uuid.uuid4())))
    result = await env.call({"order_number": "1001", "email": EMAIL})
    assert (result.ok, result.error_code) == (False, "tenant_mismatch")
    assert result.data is None


@pytest.mark.unit
@pytest.mark.security
async def test_repeated_failures_lock_verification_and_stop_source_calls():
    env = _env()
    for _ in range(MAX_VERIFICATION_FAILURES):
        await env.call({"order_number": "1001", "email": "guess@example.com"})
    calls_before = len(env.source.calls)
    result = await env.call({"order_number": "1001", "email": EMAIL})  # correct now
    assert (result.ok, result.error_code) == (False, "permission_denied")
    assert len(env.source.calls) == calls_before


@pytest.mark.unit
@pytest.mark.security
async def test_unknown_orders_also_count_towards_the_lock_so_enumeration_is_bounded():
    env = _env()
    for n in range(MAX_VERIFICATION_FAILURES):
        await env.call({"order_number": f"90{n}", "email": EMAIL})
    result = await env.call({"order_number": "1001", "email": EMAIL})
    assert result.error_code == "permission_denied"


@pytest.mark.unit
@pytest.mark.security
async def test_the_lock_is_per_conversation_and_per_organisation():
    limiter = VerificationLimiter()
    locked = Env(FakeOrderSource(_default_records()), limiter=limiter)
    for _ in range(MAX_VERIFICATION_FAILURES):
        await locked.call({"order_number": "1001", "email": "x@example.com"})
    other_conversation = Env(
        FakeOrderSource(_default_records()), limiter=limiter, org=locked.org
    )
    other_org = Env(FakeOrderSource(_default_records()), limiter=limiter)
    assert (await locked.call({"order_number": "1001", "email": EMAIL})).ok is False
    assert (await other_conversation.call({"order_number": "1001", "email": EMAIL})).ok
    assert (await other_org.call({"order_number": "1001", "email": EMAIL})).ok


@pytest.mark.unit
async def test_a_successful_verification_clears_earlier_failures():
    env = _env()
    for _ in range(MAX_VERIFICATION_FAILURES - 1):
        await env.call({"order_number": "1001", "email": "x@example.com"})
    assert (await env.call({"order_number": "1001", "email": EMAIL})).data["found"]
    for _ in range(MAX_VERIFICATION_FAILURES - 1):
        await env.call({"order_number": "1001", "email": "x@example.com"})
    assert (await env.call({"order_number": "1001", "email": EMAIL})).ok is True


@pytest.mark.unit
@pytest.mark.security
async def test_the_lock_expires_after_the_window():
    now = [1000.0]
    limiter = VerificationLimiter(window_seconds=60, clock=lambda: now[0])
    env = _env(limiter=limiter)
    for _ in range(MAX_VERIFICATION_FAILURES):
        await env.call({"order_number": "1001", "email": "x@example.com"})
    assert (await env.call({"order_number": "1001", "email": EMAIL})).ok is False
    now[0] += 61
    assert (await env.call({"order_number": "1001", "email": EMAIL})).data["found"]


@pytest.mark.unit
def test_the_limiter_is_bounded_and_evicts_the_oldest_entries():
    limiter = VerificationLimiter(capacity=3)
    keys = [(uuid.uuid4(), uuid.uuid4()) for _ in range(5)]
    for key in keys:
        limiter.record_failure(*key)
    assert limiter.size() <= 3


@pytest.mark.unit
@pytest.mark.security
async def test_a_call_without_a_conversation_is_refused_before_any_lookup():
    env = _env(conversation=False)
    result = await env.call({"order_number": "1001", "email": EMAIL})
    assert (result.ok, result.error_code) == (False, "invalid_context")
    assert env.source.calls == []


@pytest.mark.unit
@pytest.mark.security
@pytest.mark.parametrize(
    "arguments",
    [
        {},
        {"order_number": "1001"},  # no factor
        {"order_number": "1001", "email": EMAIL, "postcode": POSTCODE},  # both
        {"email": EMAIL},
        {"order_number": "", "email": EMAIL},
        {"order_number": "1" * 41, "email": EMAIL},
        {"order_number": "10 01; DROP", "email": EMAIL},
        {"order_number": "1001", "email": "not-an-email"},
        {"order_number": "1001", "email": "a@b.co" + "x" * 300},
        {"order_number": "1001", "postcode": "x" * 20},
        {"order_number": "1001", "postcode": ""},
        {"order_number": 1001, "email": EMAIL},
        {"order_number": "1001", "email": EMAIL, "organisation_id": str(uuid.uuid4())},
        {"order_number": "1001", "email": EMAIL, "store_url": "https://evil.example"},
    ],
)
async def test_invalid_or_smuggled_arguments_never_reach_the_source(arguments):
    env = _env()
    result = await env.call(arguments)
    assert (result.ok, result.error_code) == (False, "invalid_input")
    assert env.source.calls == []


@pytest.mark.unit
@pytest.mark.security
async def test_invalid_input_does_not_count_as_a_verification_failure():
    env = _env()
    for _ in range(MAX_VERIFICATION_FAILURES + 2):
        await env.call({"order_number": "", "email": EMAIL})
    assert (await env.call({"order_number": "1001", "email": EMAIL})).ok is True


@pytest.mark.unit
@pytest.mark.security
async def test_without_the_capability_nothing_runs():
    env = _env(capabilities=("knowledge.view",))
    result = await env.call({"order_number": "1001", "email": EMAIL})
    assert (result.ok, result.error_code) == (False, "permission_denied")
    assert env.source.calls == [] and env.resolver.calls == []


@pytest.mark.unit
@pytest.mark.security
@pytest.mark.parametrize("status", ["disconnected", "error", "pending"])
async def test_an_unavailable_integration_never_reaches_the_source(status):
    env = _env(binding_over={"available": False, "status": status})
    result = await env.call({"order_number": "1001", "email": EMAIL})
    assert (result.ok, result.error_code) == (False, "integration_unavailable")
    assert env.source.calls == []


@pytest.mark.unit
async def test_the_source_receives_the_binding_and_the_normalised_order_number():
    env = _env()
    await env.call({"order_number": " 1001 ", "email": EMAIL})
    assert env.source.calls[0]["binding"].organisation_id == env.org
    assert env.source.calls[0]["order_number"] == "1001"


@pytest.mark.unit
async def test_a_retryable_source_error_is_retried_then_fails_closed_without_a_strike():
    source = FakeOrderSource(error=ToolProviderError("down", retryable=True))
    env = Env(source)
    result = await env.call({"order_number": "1001", "email": EMAIL})
    assert (result.ok, result.error_code) == (False, "provider_error")
    assert len(source.calls) == 2
    # Provider outages are not guesses: they must not lock the customer out.
    source.error = None
    source.records = _default_records()
    for _ in range(MAX_VERIFICATION_FAILURES):
        await env.call({"order_number": "1001", "email": EMAIL})
    assert (await env.call({"order_number": "1001", "email": EMAIL})).ok is True


@pytest.mark.unit
@pytest.mark.security
async def test_a_source_error_message_never_reaches_the_result():
    env = Env(FakeOrderSource(error=RuntimeError("api-key-abc at db.internal")))
    result = await env.call({"order_number": "1001", "email": EMAIL})
    assert result.ok is False
    assert "api-key-abc" not in result.model_dump_json()


@pytest.mark.unit
async def test_optional_fulfilment_fields_may_be_absent():
    env = Env(
        FakeOrderSource(
            _default_records(
                status="processing",
                shipped_on=None,
                carrier=None,
                tracking_number=None,
                estimated_delivery=None,
            )
        )
    )
    result = await env.call({"order_number": "1001", "email": EMAIL})
    assert result.ok is True
    assert result.data["order"]["shipped_on"] is None
    assert result.data["order"]["tracking_number"] is None


@pytest.mark.unit
def test_no_order_source_is_configured_in_the_default_app():
    from src.main import create_app
    from tests.hop2 import make_settings

    app = create_app(settings=make_settings())
    assert NAME not in app.state.tool_registry.names()


@pytest.mark.unit
@pytest.mark.security
async def test_a_source_returning_a_different_order_is_treated_as_not_found():
    # A buggy or hostile source must not let one order be read under another's number.
    env = Env(
        FakeOrderSource(lambda b, n: _record(b.organisation_id, order_number="2002"))
    )
    result = await env.call({"order_number": "1001", "email": EMAIL})
    assert result.ok is True
    assert result.data == UNKNOWN
