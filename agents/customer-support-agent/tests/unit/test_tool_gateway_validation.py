"""Task 8.09 - the validator wired into the gateway, and the app wiring (RED)."""

from __future__ import annotations

import logging
import uuid

import pytest

from src.modules.tools.exceptions import (
    IntegrationLookupError,
    InvalidToolError,
    TenantMismatchError,
)
from src.modules.tools.gateway import ToolGateway
from src.modules.tools.integrations import DjangoIntegrationResolver
from src.modules.tools.registry import ToolRegistry
from src.modules.tools.validator import ToolValidator, ensure_same_tenant
from tests.tool_helpers import (
    CAPABILITY,
    INTEGRATION_TYPE,
    EchoOutput,
    FakeResolver,
    FakeTool,
    make_binding,
    make_call,
    make_context,
)


def _gateway(resolver, *tools):
    registry = ToolRegistry()
    for tool in tools:
        registry.register(tool)
    return ToolGateway(
        registry, validator=ToolValidator(resolver), retry_backoff_seconds=0.0
    )


class IntegrationTool(FakeTool):
    """Records the binding the gateway hands to the handler."""

    def __init__(self, behaviour=None, **over):
        over.setdefault("integration_type", INTEGRATION_TYPE)
        super().__init__(behaviour, **over)
        self.bindings = []

    async def run(self, context, arguments, integration=None):
        self.bindings.append(integration)
        return await super().run(context, arguments)


@pytest.mark.unit
async def test_integration_tool_runs_with_the_binding():
    context = make_context()
    binding = make_binding(context.organisation_id)
    tool = IntegrationTool()
    result = await _gateway(FakeResolver(binding), tool).execute(make_call(), context)
    assert result.ok is True
    assert tool.bindings == [binding]
    assert result.record.integration_type == INTEGRATION_TYPE


@pytest.mark.unit
async def test_tool_without_integration_is_called_with_the_old_signature():
    tool = FakeTool()  # run(context, arguments): no integration parameter
    resolver = FakeResolver()
    result = await _gateway(resolver, tool).execute(make_call(), make_context())
    assert result.ok is True
    assert resolver.calls == []


@pytest.mark.unit
@pytest.mark.parametrize("status", ["none", "pending", "error"])
async def test_missing_integration_is_denied_and_the_handler_never_runs(status):
    context = make_context()
    binding = make_binding(
        context.organisation_id,
        available=False,
        status=status,
        connection_id=None,
        config={},
    )
    tool = IntegrationTool()
    result = await _gateway(FakeResolver(binding), tool).execute(make_call(), context)
    assert result.ok is False
    assert result.error_code == "integration_unavailable"
    assert result.record.outcome == "denied"
    assert tool.calls == 0


@pytest.mark.unit
async def test_another_tenants_binding_is_a_tenant_mismatch():
    tool = IntegrationTool()
    resolver = FakeResolver(make_binding(uuid.uuid4()))
    result = await _gateway(resolver, tool).execute(make_call(), make_context())
    assert result.error_code == "tenant_mismatch"
    assert result.record.outcome == "denied"
    assert tool.calls == 0


@pytest.mark.unit
async def test_lookup_failure_fails_closed_as_a_provider_error():
    tool = IntegrationTool()
    resolver = FakeResolver(error=IntegrationLookupError("down"))
    result = await _gateway(resolver, tool).execute(make_call(), make_context())
    assert result.error_code == "provider_error"
    assert result.record.outcome == "error"
    assert tool.calls == 0


@pytest.mark.unit
async def test_invalid_input_never_triggers_a_network_lookup():
    resolver = FakeResolver()
    result = await _gateway(resolver, IntegrationTool()).execute(
        make_call({}), make_context()
    )
    assert result.error_code == "invalid_input"
    assert resolver.calls == []


@pytest.mark.unit
async def test_missing_capability_never_triggers_a_network_lookup():
    resolver = FakeResolver()
    result = await _gateway(resolver, IntegrationTool()).execute(
        make_call(), make_context(capabilities=())
    )
    assert result.error_code == "permission_denied"
    assert resolver.calls == []


@pytest.mark.unit
async def test_slow_lookup_is_bounded_by_the_tool_timeout():
    tool = IntegrationTool(timeout_seconds=0.05)
    resolver = FakeResolver(delay=5)
    result = await _gateway(resolver, tool).execute(make_call(), make_context())
    assert result.error_code == "timeout"
    assert tool.calls == 0


@pytest.mark.unit
async def test_handler_can_refuse_a_foreign_resource_with_tenant_mismatch():
    async def foreign(_args):
        raise TenantMismatchError

    tool = IntegrationTool(foreign)
    context = make_context()
    resolver = FakeResolver(make_binding(context.organisation_id))
    result = await _gateway(resolver, tool).execute(make_call(), context)
    assert result.error_code == "tenant_mismatch"
    assert result.record.outcome == "denied"
    assert tool.calls == 1


@pytest.mark.unit
async def test_ensure_same_tenant_inside_a_handler_maps_to_tenant_mismatch():
    context = make_context()

    async def checks_provider_result(args):
        ensure_same_tenant(
            context, uuid.uuid4()
        )  # provider returned another tenant's order
        return EchoOutput(text=args.text)

    tool = IntegrationTool(checks_provider_result)
    resolver = FakeResolver(make_binding(context.organisation_id))
    result = await _gateway(resolver, tool).execute(make_call(), context)
    assert result.error_code == "tenant_mismatch"


@pytest.mark.unit
async def test_validation_denials_are_audited_once_each(caplog):
    caplog.set_level(logging.INFO, logger="ai.tools")
    context = make_context()
    resolver = FakeResolver(make_binding(uuid.uuid4()))
    await _gateway(resolver, IntegrationTool()).execute(make_call(), context)
    events = [r for r in caplog.records if r.name == "ai.tools"]
    assert len(events) == 1
    assert events[0].extra_fields["error_code"] == "tenant_mismatch"


@pytest.mark.unit
async def test_gateway_without_a_validator_keeps_the_8_05_behaviour():
    registry = ToolRegistry()
    registry.register(FakeTool())
    result = await ToolGateway(registry, retry_backoff_seconds=0.0).execute(
        make_call(), make_context()
    )
    assert result.ok is True


@pytest.mark.unit
async def test_integration_tool_needs_a_validator():
    """No validator means integration tools are refused, not unchecked."""
    registry = ToolRegistry()
    tool = IntegrationTool()
    registry.register(tool)
    result = await ToolGateway(registry, retry_backoff_seconds=0.0).execute(
        make_call(), make_context()
    )
    assert result.ok is False
    assert result.error_code == "integration_unavailable"
    assert tool.calls == 0


# --- registry rules for the new spec field -------------------------------------


@pytest.mark.unit
@pytest.mark.parametrize("bad", ["", "Shop", "1shop", "a", "my shop", "x" * 41, "../x"])
def test_registry_refuses_a_malformed_integration_type(bad):
    with pytest.raises(InvalidToolError):
        ToolRegistry().register(FakeTool(integration_type=bad))


@pytest.mark.unit
def test_registry_accepts_a_wellformed_integration_type_and_hides_it_from_the_model():
    registry = ToolRegistry()
    registry.register(FakeTool(integration_type=INTEGRATION_TYPE))
    (definition,) = registry.definitions_for([CAPABILITY])
    assert set(definition) == {"name", "description", "input_schema"}


# --- app wiring ----------------------------------------------------------------


@pytest.mark.unit
def test_app_wires_the_validator_with_the_django_resolver():
    from src.main import create_app
    from tests.hop2 import make_settings

    app = create_app(make_settings())
    validator = app.state.tool_gateway._validator
    assert isinstance(validator, ToolValidator)
    assert isinstance(validator._resolver, DjangoIntegrationResolver)
