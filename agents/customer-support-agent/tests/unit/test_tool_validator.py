"""Task 8.09 - independent tool permission, tenant and integration validator (RED).

The validator re-checks, on its own, what the gateway already decided: a bug in one
layer must not open the other. It never trusts the model, the arguments or a
resolver answer that names another tenant.
"""

from __future__ import annotations

import asyncio
import uuid

import pytest

from src.modules.tools.exceptions import (
    IntegrationLookupError,
    TenantMismatchError,
    ToolValidationError,
)
from src.modules.tools.validator import ToolValidator, ensure_same_tenant
from tests.tool_helpers import (
    CAPABILITY,
    INTEGRATION_TYPE,
    FakeResolver,
    FakeTool,
    make_binding,
    make_context,
)


def _spec(**over):
    return FakeTool(**over).spec


async def _code(validator, spec, context):
    with pytest.raises(ToolValidationError) as caught:
        await validator.validate(spec, context)
    return caught.value.code


@pytest.mark.unit
async def test_valid_tool_without_integration_needs_no_lookup():
    resolver = FakeResolver()
    result = await ToolValidator(resolver).validate(_spec(), make_context())
    assert result is None
    assert resolver.calls == []


@pytest.mark.unit
async def test_missing_capability_is_permission_denied():
    validator = ToolValidator(FakeResolver())
    code = await _code(validator, _spec(), make_context(capabilities=()))
    assert code == "permission_denied"


@pytest.mark.unit
async def test_destructive_is_unsafe_even_with_the_capability():
    spec = _spec(
        name="cancel_order",
        required_capability="tools.cancel_order",
        risk="destructive",
    )
    context = make_context(("tools.cancel_order",))
    assert (
        await _code(ToolValidator(FakeResolver()), spec, context) == "unsafe_operation"
    )


@pytest.mark.unit
async def test_destructive_is_unsafe_before_the_capability_is_considered():
    spec = _spec(
        name="cancel_order",
        required_capability="tools.cancel_order",
        risk="destructive",
    )
    assert (
        await _code(ToolValidator(FakeResolver()), spec, make_context(()))
        == "unsafe_operation"
    )


@pytest.mark.unit
async def test_write_requires_approval():
    spec = _spec(
        name="refund_order", required_capability="tools.refund_order", risk="write"
    )
    context = make_context(("tools.refund_order",))
    assert (
        await _code(ToolValidator(FakeResolver()), spec, context) == "approval_required"
    )


@pytest.mark.unit
async def test_internal_write_needs_a_conversation():
    spec = _spec(
        name="create_support_ticket",
        required_capability="tools.create_support_ticket",
        risk="internal_write",
    )
    validator = ToolValidator(FakeResolver())
    context = make_context(("tools.create_support_ticket",))
    assert await _code(validator, spec, context) == "permission_denied"
    ok = make_context(("tools.create_support_ticket",), conversation_id=uuid.uuid4())
    assert await validator.validate(spec, ok) is None


@pytest.mark.unit
async def test_nil_organisation_is_an_invalid_context():
    context = make_context(organisation_id=uuid.UUID(int=0))
    assert (
        await _code(ToolValidator(FakeResolver()), _spec(), context)
        == "invalid_context"
    )


@pytest.mark.unit
async def test_a_non_context_object_is_an_invalid_context():
    class Forged:
        organisation_id = uuid.uuid4()
        allowed_capabilities = [CAPABILITY]

    assert (
        await _code(ToolValidator(FakeResolver()), _spec(), Forged())
        == "invalid_context"
    )


@pytest.mark.unit
async def test_connected_integration_returns_the_binding():
    context = make_context()
    binding = make_binding(context.organisation_id)
    resolver = FakeResolver(binding)
    result = await ToolValidator(resolver).validate(
        _spec(integration_type=INTEGRATION_TYPE), context
    )
    assert result == binding
    assert resolver.calls == [(context.organisation_id, INTEGRATION_TYPE)]


@pytest.mark.unit
@pytest.mark.parametrize("status", ["pending", "error", "none", "disconnected"])
async def test_not_connected_integration_is_unavailable(status):
    context = make_context()
    binding = make_binding(
        context.organisation_id,
        available=False,
        status=status,
        connection_id=None,
        config={},
    )
    validator = ToolValidator(FakeResolver(binding))
    code = await _code(validator, _spec(integration_type=INTEGRATION_TYPE), context)
    assert code == "integration_unavailable"


@pytest.mark.unit
async def test_available_flag_and_status_must_agree():
    context = make_context()
    binding = make_binding(context.organisation_id, available=True, status="error")
    validator = ToolValidator(FakeResolver(binding))
    code = await _code(validator, _spec(integration_type=INTEGRATION_TYPE), context)
    assert code == "integration_unavailable"


@pytest.mark.unit
async def test_binding_for_another_organisation_is_a_tenant_mismatch():
    context = make_context()
    validator = ToolValidator(FakeResolver(make_binding(uuid.uuid4())))
    code = await _code(validator, _spec(integration_type=INTEGRATION_TYPE), context)
    assert code == "tenant_mismatch"


@pytest.mark.unit
async def test_binding_for_another_integration_type_is_unavailable():
    context = make_context()
    binding = make_binding(context.organisation_id, integration_type="other_store")
    validator = ToolValidator(FakeResolver(binding))
    code = await _code(validator, _spec(integration_type=INTEGRATION_TYPE), context)
    assert code == "integration_unavailable"


@pytest.mark.unit
async def test_connected_binding_without_a_connection_id_is_refused():
    context = make_context()
    binding = make_binding(context.organisation_id, connection_id=None)
    validator = ToolValidator(FakeResolver(binding))
    code = await _code(validator, _spec(integration_type=INTEGRATION_TYPE), context)
    assert code == "integration_unavailable"


@pytest.mark.unit
async def test_lookup_failure_fails_closed_as_provider_error():
    validator = ToolValidator(FakeResolver(error=IntegrationLookupError("django down")))
    code = await _code(
        validator, _spec(integration_type=INTEGRATION_TYPE), make_context()
    )
    assert code == "provider_error"


@pytest.mark.unit
async def test_lookup_is_not_made_when_an_earlier_check_fails():
    resolver = FakeResolver()
    spec = _spec(integration_type=INTEGRATION_TYPE)
    await _code(ToolValidator(resolver), spec, make_context(capabilities=()))
    assert resolver.calls == []


@pytest.mark.unit
async def test_validation_error_messages_carry_no_ids():
    context = make_context()
    binding = make_binding(uuid.uuid4())
    with pytest.raises(ToolValidationError) as caught:
        await ToolValidator(FakeResolver(binding)).validate(
            _spec(integration_type=INTEGRATION_TYPE), context
        )
    assert str(context.organisation_id) not in str(caught.value)
    assert str(binding.organisation_id) not in str(caught.value)


@pytest.mark.unit
async def test_cancellation_is_not_swallowed():
    resolver = FakeResolver(delay=5)
    task = asyncio.create_task(
        ToolValidator(resolver).validate(
            _spec(integration_type=INTEGRATION_TYPE), make_context()
        )
    )
    await asyncio.sleep(0.01)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


# --- target resource tenant check, for tool handlers ---------------------------


@pytest.mark.unit
def test_ensure_same_tenant_accepts_the_callers_organisation():
    context = make_context()
    ensure_same_tenant(context, context.organisation_id)
    ensure_same_tenant(context, str(context.organisation_id))


@pytest.mark.unit
@pytest.mark.parametrize(
    "other", [None, "", "not-a-uuid", 5, uuid.uuid4(), str(uuid.uuid4())]
)
def test_ensure_same_tenant_refuses_everything_else(other):
    context = make_context()
    with pytest.raises(TenantMismatchError) as caught:
        ensure_same_tenant(context, other)
    assert caught.value.code == "tenant_mismatch"
    assert str(context.organisation_id) not in str(caught.value)
    if isinstance(other, (uuid.UUID, str)) and other:
        assert str(other) not in str(caught.value)
