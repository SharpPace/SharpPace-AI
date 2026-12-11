"""Task 8.05 - agent-local tool registry: registration and model-visible definitions.

RED phase: ``src.modules.tools`` does not exist yet, so every test here fails at import.
"""

from __future__ import annotations

import pytest
from pydantic import BaseModel, ConfigDict

from src.modules.agent_runtime.descriptor import DECLARED_CAPABILITIES
from src.modules.tools.exceptions import DuplicateToolError, InvalidToolError
from src.modules.tools.registry import ToolRegistry
from tests.tool_helpers import CAPABILITY, FakeTool


class LaxInput(BaseModel):
    """Extra keys allowed: a tool author mistake the registry must refuse."""

    text: str


class Inner(BaseModel):
    """Nested model that tolerates extra keys."""

    value: str


class NestedLaxInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    inner: Inner


class NestedLaxOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    inner: Inner


def _tool(**over) -> FakeTool:
    return FakeTool(**over)


@pytest.mark.unit
def test_registry_is_empty_by_default():
    registry = ToolRegistry()
    assert registry.names() == []
    assert registry.get("echo") is None
    assert registry.definitions_for([CAPABILITY]) == []


@pytest.mark.unit
def test_register_and_get():
    registry = ToolRegistry()
    tool = _tool()
    registry.register(tool)
    assert registry.names() == ["echo"]
    assert registry.get("echo") is tool


@pytest.mark.unit
def test_duplicate_name_is_refused():
    registry = ToolRegistry()
    registry.register(_tool())
    with pytest.raises(DuplicateToolError):
        registry.register(_tool(description="Another echo."))


@pytest.mark.unit
@pytest.mark.parametrize(
    "name", ["", "Echo", "1echo", "e", "echo tool", "echo-tool", "x" * 65]
)
def test_invalid_tool_names_are_refused(name):
    with pytest.raises(InvalidToolError):
        ToolRegistry().register(_tool(name=name))


@pytest.mark.unit
def test_input_model_must_forbid_extra_keys():
    with pytest.raises(InvalidToolError):
        ToolRegistry().register(_tool(input_model=LaxInput))


@pytest.mark.unit
def test_output_model_must_forbid_extra_keys():
    with pytest.raises(InvalidToolError):
        ToolRegistry().register(_tool(output_model=LaxInput))


@pytest.mark.unit
def test_nested_models_must_also_forbid_extra_keys():
    """A lax nested model would let the model smuggle keys past the top-level check."""
    with pytest.raises(InvalidToolError):
        ToolRegistry().register(_tool(input_model=NestedLaxInput))
    with pytest.raises(InvalidToolError):
        ToolRegistry().register(_tool(output_model=NestedLaxOutput))


@pytest.mark.unit
@pytest.mark.parametrize(
    "bad",
    [
        "",
        "agents.execute",
        "tools.",
        "knowledge.view",
        "tools.echo.read",  # three-part: the revised plan uses strict two-part names
        "tools.Echo",
        "tools.e",
        "tools.echo-text",
        "tools." + "x" * 65,
    ],
)
def test_capability_must_be_a_two_part_tools_name(bad):
    with pytest.raises(InvalidToolError):
        ToolRegistry().register(_tool(required_capability=bad))


@pytest.mark.unit
@pytest.mark.parametrize(
    "field,value",
    [
        ("timeout_seconds", 0),
        ("timeout_seconds", -1),
        ("timeout_seconds", 11),
        ("max_attempts", 0),
        ("max_attempts", 3),
    ],
)
def test_timeout_and_attempts_are_bounded(field, value):
    with pytest.raises(InvalidToolError):
        ToolRegistry().register(_tool(**{field: value}))


@pytest.mark.unit
def test_unknown_risk_class_is_refused():
    with pytest.raises(InvalidToolError):
        ToolRegistry().register(_tool(risk="admin"))


@pytest.mark.unit
@pytest.mark.parametrize("risk", ["internal_write", "write", "destructive"])
def test_only_read_tools_may_retry(risk):
    """Any non-read call must never be repeated automatically."""
    with pytest.raises(InvalidToolError):
        ToolRegistry().register(_tool(risk=risk, max_attempts=2))


@pytest.mark.unit
def test_registry_can_require_capabilities_the_agent_declares():
    """With a declared set, a tool gated by an undeclared capability is refused."""
    registry = ToolRegistry(declared_capabilities=DECLARED_CAPABILITIES)
    registry.register(
        _tool(name="get_order_status", required_capability="tools.get_order_status")
    )
    with pytest.raises(InvalidToolError):
        registry.register(
            _tool(name="sneaky_tool", required_capability="tools.sneaky_tool")
        )


@pytest.mark.unit
def test_definitions_only_include_granted_tools():
    registry = ToolRegistry()
    registry.register(_tool())
    registry.register(_tool(name="other_tool", required_capability="tools.other_tool"))
    visible = registry.definitions_for([CAPABILITY])
    assert [d["name"] for d in visible] == ["echo"]
    assert registry.definitions_for([]) == []


@pytest.mark.unit
def test_definition_shape_has_no_internals():
    registry = ToolRegistry()
    registry.register(_tool())
    (definition,) = registry.definitions_for([CAPABILITY])
    assert set(definition) == {"name", "description", "input_schema"}
    assert definition["input_schema"]["properties"]["text"]["maxLength"] == 50
    assert definition["input_schema"]["additionalProperties"] is False


@pytest.mark.unit
def test_internal_write_tools_are_offered_when_granted():
    registry = ToolRegistry()
    registry.register(
        _tool(
            name="create_support_ticket",
            required_capability="tools.create_support_ticket",
            risk="internal_write",
            max_attempts=1,
        )
    )
    assert [
        d["name"] for d in registry.definitions_for(["tools.create_support_ticket"])
    ] == ["create_support_ticket"]


@pytest.mark.unit
@pytest.mark.parametrize("risk", ["write", "destructive"])
def test_write_and_destructive_tools_are_never_offered_to_the_model(risk):
    registry = ToolRegistry()
    registry.register(
        _tool(name="cancel_order", required_capability="tools.cancel_order", risk=risk)
    )
    assert registry.definitions_for(["tools.cancel_order"]) == []


@pytest.mark.unit
def test_tool_spec_is_immutable():
    spec = _tool().spec
    with pytest.raises((TypeError, ValueError)):
        spec.name = "renamed"  # type: ignore[misc]
