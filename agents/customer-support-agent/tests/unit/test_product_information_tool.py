"""Task 8.06 - the read-only get_product_information tool (platform-neutral)."""

from __future__ import annotations

import uuid

import pytest

from src.modules.agent_runtime.descriptor import DECLARED_CAPABILITIES
from src.modules.tools.exceptions import ToolProviderError
from src.modules.tools.product_information import (
    INTEGRATION_TYPE,
    PRODUCT_CAPABILITY,
    GetProductInformationTool,
    ProductRecord,
)
from src.modules.tools.registry import ToolRegistry
from src.modules.tools.validator import ToolValidator
from tests.tool_helpers import (
    FakeResolver,
    make_binding,
    make_call,
    make_context,
    make_gateway,
)

NAME = "get_product_information"


def _record(org, **over) -> ProductRecord:
    values = dict(
        organisation_id=org,
        product_id="sku-1",
        name="Blue Mug",
        description="A sturdy blue mug.",
        price="9.99",
        currency="GBP",
        availability="in_stock",
    )
    values.update(over)
    return ProductRecord(**values)


class FakeSource:
    def __init__(self, records=None, error=None):
        self.records = records
        self.error = error
        self.calls: list[dict] = []

    async def search(self, *, binding, query, limit):
        self.calls.append({"binding": binding, "query": query, "limit": limit})
        if self.error is not None:
            raise self.error
        records = self.records(binding) if callable(self.records) else self.records
        return list(records or [])


def _setup(source, *, binding_over=None, capabilities=(PRODUCT_CAPABILITY,)):
    org = uuid.uuid4()
    context = make_context(capabilities, organisation_id=org)
    binding = make_binding(
        org, integration_type=INTEGRATION_TYPE, **(binding_over or {})
    )
    resolver = FakeResolver(binding=binding)
    gateway = make_gateway(
        GetProductInformationTool(source), validator=ToolValidator(resolver)
    )
    return org, context, gateway, resolver


def _call(query="mug", **kw):
    return make_call({"query": query}, name=NAME, **kw)


@pytest.mark.unit
def test_spec_is_a_bounded_read_tool_on_the_declared_capability():
    spec = GetProductInformationTool(FakeSource()).spec
    assert spec.name == NAME
    assert spec.risk == "read"
    assert (
        spec.required_capability
        == PRODUCT_CAPABILITY
        == "tools.get_product_information"
    )
    assert spec.integration_type == INTEGRATION_TYPE
    assert 3 <= spec.timeout_seconds <= 5
    assert spec.max_attempts <= 2
    ToolRegistry(declared_capabilities=DECLARED_CAPABILITIES).register(
        GetProductInformationTool(FakeSource())
    )


@pytest.mark.unit
async def test_a_granted_call_returns_minimised_product_data():
    source = FakeSource(lambda binding: [_record(binding.organisation_id)])
    _, context, gateway, _ = _setup(source)
    result = await gateway.execute(_call("blue mug"), context)
    assert result.ok is True
    assert result.data == {
        "products": [
            {
                "product_id": "sku-1",
                "name": "Blue Mug",
                "description": "A sturdy blue mug.",
                "price": "9.99",
                "currency": "GBP",
                "availability": "in_stock",
            }
        ]
    }
    assert source.calls[0]["query"] == "blue mug"
    assert "organisation_id" not in str(result.data)


@pytest.mark.unit
async def test_no_match_is_a_successful_empty_result():
    source = FakeSource([])
    _, context, gateway, _ = _setup(source)
    result = await gateway.execute(_call("nothing"), context)
    assert result.ok is True
    assert result.data == {"products": []}


@pytest.mark.unit
@pytest.mark.security
async def test_a_record_from_another_organisation_is_refused():
    source = FakeSource(lambda binding: [_record(uuid.uuid4())])
    _, context, gateway, _ = _setup(source)
    result = await gateway.execute(_call(), context)
    assert result.ok is False
    assert result.error_code == "tenant_mismatch"
    assert result.data is None


@pytest.mark.unit
@pytest.mark.security
async def test_one_foreign_record_among_valid_ones_refuses_the_whole_result():
    def records(binding):
        return [_record(binding.organisation_id), _record(uuid.uuid4(), product_id="x")]

    _, context, gateway, _ = _setup(FakeSource(records))
    result = await gateway.execute(_call(), context)
    assert (result.ok, result.error_code) == (False, "tenant_mismatch")


@pytest.mark.unit
@pytest.mark.security
async def test_the_source_receives_the_resolved_binding_not_model_input():
    source = FakeSource(lambda binding: [])
    org, context, gateway, _ = _setup(source)
    await gateway.execute(_call(), context)
    assert source.calls[0]["binding"].organisation_id == org
    assert source.calls[0]["limit"] <= 5


@pytest.mark.unit
@pytest.mark.security
@pytest.mark.parametrize(
    "arguments",
    [
        {},
        {"query": ""},
        {"query": "x" * 201},
        {"query": "mug", "organisation_id": str(uuid.uuid4())},
        {"query": "mug", "store_url": "https://evil.example"},
        {"query": 5},
    ],
)
async def test_invalid_or_smuggled_arguments_never_reach_the_source(arguments):
    source = FakeSource([])
    _, context, gateway, _ = _setup(source)
    result = await gateway.execute(make_call(arguments, name=NAME), context)
    assert (result.ok, result.error_code) == (False, "invalid_input")
    assert source.calls == []


@pytest.mark.unit
@pytest.mark.security
async def test_without_the_capability_nothing_runs():
    source = FakeSource([])
    _, context, gateway, resolver = _setup(source, capabilities=("knowledge.view",))
    result = await gateway.execute(_call(), context)
    assert (result.ok, result.error_code) == (False, "permission_denied")
    assert source.calls == [] and resolver.calls == []


@pytest.mark.unit
@pytest.mark.security
@pytest.mark.parametrize("status", ["disconnected", "error", "pending"])
async def test_an_unavailable_integration_never_reaches_the_source(status):
    source = FakeSource([])
    _, context, gateway, _ = _setup(
        source, binding_over={"available": False, "status": status}
    )
    result = await gateway.execute(_call(), context)
    assert (result.ok, result.error_code) == (False, "integration_unavailable")
    assert source.calls == []


@pytest.mark.unit
async def test_a_retryable_source_error_is_retried_once_then_fails_closed():
    source = FakeSource(error=ToolProviderError("down", retryable=True))
    _, context, gateway, _ = _setup(source)
    result = await gateway.execute(_call(), context)
    assert (result.ok, result.error_code) == (False, "provider_error")
    assert len(source.calls) == 2


@pytest.mark.unit
@pytest.mark.security
async def test_a_source_error_message_never_reaches_the_result():
    source = FakeSource(error=RuntimeError("secret-token-abc at db.internal"))
    _, context, gateway, _ = _setup(source)
    result = await gateway.execute(_call(), context)
    assert result.ok is False
    assert "secret-token-abc" not in result.model_dump_json()


@pytest.mark.unit
async def test_long_descriptions_are_truncated_and_results_capped():
    def records(binding):
        return [
            _record(binding.organisation_id, product_id=f"s{i}", description="d" * 5000)
            for i in range(20)
        ]

    _, context, gateway, _ = _setup(FakeSource(records))
    result = await gateway.execute(_call(), context)
    assert result.ok is True
    products = result.data["products"]
    assert len(products) <= 5
    assert all(len(p["description"]) <= 500 for p in products)


@pytest.mark.unit
@pytest.mark.security
@pytest.mark.parametrize("availability", ["maybe", "", "IN_STOCK "])
async def test_an_unknown_availability_value_is_an_invalid_output(availability):
    def records(binding):
        return [_record(binding.organisation_id, availability=availability)]

    _, context, gateway, _ = _setup(FakeSource(records))
    result = await gateway.execute(_call(), context)
    assert (result.ok, result.error_code) == (False, "invalid_output")


@pytest.mark.unit
def test_no_product_source_is_configured_in_the_default_app():
    from src.main import create_app
    from tests.hop2 import make_settings

    app = create_app(settings=make_settings())
    assert NAME not in app.state.tool_registry.names()
