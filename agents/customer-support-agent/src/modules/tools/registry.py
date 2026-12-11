"""Explicit, agent-local tool registry. Nothing is available unless registered."""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable, Collection, Iterable
from typing import Any, Protocol

from pydantic import BaseModel

from src.modules.tools.exceptions import DuplicateToolError, InvalidToolError
from src.modules.tools.schemas import (
    MODEL_VISIBLE_RISKS,
    RISK_READ,
    RISKS,
    ToolSpec,
)

_NAME_RE = re.compile(r"^[a-z][a-z0-9_]{2,63}$")
_CAPABILITY_RE = re.compile(r"^tools\.[a-z][a-z0-9_]{2,63}$")
_INTEGRATION_RE = re.compile(r"^[a-z][a-z0-9_]{1,39}$")
MAX_TIMEOUT_SECONDS = 10.0
MAX_READ_ATTEMPTS = 2


class Tool(Protocol):
    """A tool is a spec plus an async handler that receives the trusted context."""

    spec: ToolSpec

    # Handlers differ in extra keyword arguments (for example ``integration``), so
    # the call shape is checked by the gateway rather than by this protocol.
    @property
    def run(self) -> Callable[..., Awaitable[BaseModel]]: ...


def _forbids_extra(schema: Any) -> bool:
    """True when every object schema in the tree sets additionalProperties false."""
    if isinstance(schema, dict):
        if "properties" in schema and schema.get("additionalProperties") is not False:
            return False
        return all(_forbids_extra(value) for value in schema.values())
    if isinstance(schema, list):
        return all(_forbids_extra(value) for value in schema)
    return True


def _validate(spec: ToolSpec, declared: Collection[str] | None) -> None:
    if not _NAME_RE.fullmatch(spec.name):
        raise InvalidToolError(
            "tool name must be snake_case, 3-64 chars, start with a letter"
        )
    if not _CAPABILITY_RE.fullmatch(spec.required_capability):
        raise InvalidToolError("capability must look like tools.<action>")
    if declared is not None and spec.required_capability not in declared:
        raise InvalidToolError("capability is not declared by this agent")
    if spec.integration_type is not None and not _INTEGRATION_RE.fullmatch(
        spec.integration_type
    ):
        raise InvalidToolError("integration type must be snake_case, 2-40 chars")
    if spec.risk not in RISKS:
        raise InvalidToolError("unknown risk class")
    if (
        isinstance(spec.timeout_seconds, bool)
        or not 0 < spec.timeout_seconds <= MAX_TIMEOUT_SECONDS
    ):
        raise InvalidToolError("timeout out of range")
    limit = MAX_READ_ATTEMPTS if spec.risk == RISK_READ else 1
    if not 1 <= spec.max_attempts <= limit:
        raise InvalidToolError("max_attempts out of range for this risk class")
    for model in (spec.input_model, spec.output_model):
        if not _forbids_extra(model.model_json_schema()):
            raise InvalidToolError("input and output models must forbid extra keys")


class ToolRegistry:
    def __init__(self, declared_capabilities: Iterable[str] | None = None) -> None:
        self._tools: dict[str, Tool] = {}
        self._declared = (
            None if declared_capabilities is None else frozenset(declared_capabilities)
        )

    def register(self, tool: Tool) -> None:
        spec = tool.spec
        _validate(spec, self._declared)
        if spec.name in self._tools:
            raise DuplicateToolError(f"tool already registered: {spec.name}")
        self._tools[spec.name] = tool

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def names(self) -> list[str]:
        return sorted(self._tools)

    def definitions_for(self, granted: Iterable[str]) -> list[dict[str, Any]]:
        """Definitions the model may see: granted, and only read or internal_write."""
        allowed = set(granted)
        return [
            {
                "name": tool.spec.name,
                "description": tool.spec.description,
                "input_schema": tool.spec.input_model.model_json_schema(),
            }
            for name in self.names()
            if (tool := self._tools[name]).spec.risk in MODEL_VISIBLE_RISKS
            and tool.spec.required_capability in allowed
        ]
