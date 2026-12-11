"""Tool gateway: the only path from a model-proposed call to a tool handler.

Order: unknown tool, destructive ban, capability, write approval, internal-write
scope, input validation, run (timeout and bounded retry), output validation.
The model supplies only a name, a call id and arguments; identity and grants
come from the signed ``ExecutionContext``.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import math
import time
from collections import OrderedDict
from collections.abc import Iterable
from typing import Any

from pydantic import BaseModel, ValidationError

from src.infrastructure.logging import log_event
from src.modules.execution_context.schemas import ExecutionContext
from src.modules.tools.exceptions import ToolProviderError, ToolValidationError
from src.modules.tools.integrations import IntegrationBinding
from src.modules.tools.registry import Tool, ToolRegistry
from src.modules.tools.schemas import (
    DENIED_CODES,
    ERROR_MESSAGES,
    RISK_DESTRUCTIVE,
    RISK_INTERNAL_WRITE,
    RISK_READ,
    RISK_WRITE,
    ToolCall,
    ToolCallRecord,
    ToolResult,
    ToolSpec,
)
from src.modules.tools.validator import ToolValidator

logger = logging.getLogger("ai.tools")

MAX_INPUT_BYTES = 8 * 1024
MAX_OUTPUT_BYTES = 16 * 1024
DEFAULT_DEDUPE_CAPACITY = 1024
_BACKOFF_CAP_SECONDS = 1.0

_DedupeKey = tuple[str, str | None, str]


def _canonical(value: Any) -> str:
    """Compact sorted JSON. Raises for NaN, Infinity and non-JSON values."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _has_non_finite(value: Any) -> bool:
    if isinstance(value, float):
        return not math.isfinite(value)
    if isinstance(value, dict):
        return any(_has_non_finite(v) for v in value.values())
    if isinstance(value, (list, tuple, set, frozenset)):
        return any(_has_non_finite(v) for v in value)
    return False


def _outcome(code: str) -> str:
    return "denied" if code in DENIED_CODES else "error"


class ToolGateway:
    def __init__(
        self,
        registry: ToolRegistry,
        *,
        validator: ToolValidator | None = None,
        retry_backoff_seconds: float = 0.2,
        dedupe_capacity: int = DEFAULT_DEDUPE_CAPACITY,
    ) -> None:
        self._registry = registry
        self._validator = validator
        self._backoff = min(max(retry_backoff_seconds, 0.0), _BACKOFF_CAP_SECONDS)
        self._capacity = max(dedupe_capacity, 1)
        self._seen: OrderedDict[_DedupeKey, ToolResult] = OrderedDict()

    def risk_of(self, name: str) -> str | None:
        """The risk tier of a registered tool, or None if it is not registered."""
        tool = self._registry.get(name)
        return tool.spec.risk if tool is not None else None

    def definitions_for(self, granted: Iterable[str]) -> list[dict[str, Any]]:
        """Model-visible definitions for the granted capabilities."""
        return self._registry.definitions_for(granted)

    async def execute(self, call: ToolCall, context: ExecutionContext) -> ToolResult:
        key: _DedupeKey = (
            str(context.organisation_id),
            str(context.conversation_id) if context.conversation_id else None,
            call.call_id,
        )
        cached = self._seen.get(key)
        if cached is not None:
            self._seen.move_to_end(key)
            log_event(
                logger, "tool_call_duplicate", tool_name=call.name, call_id=call.call_id
            )
            return cached

        result = await self._run(call, context)
        self._remember(key, result)
        log_event(logger, "tool_call", **result.record.model_dump(exclude_none=True))
        return result

    def _remember(self, key: _DedupeKey, result: ToolResult) -> None:
        self._seen[key] = result
        while len(self._seen) > self._capacity:
            self._seen.popitem(last=False)

    async def _run(self, call: ToolCall, context: ExecutionContext) -> ToolResult:
        started = time.perf_counter()
        tool = self._registry.get(call.name)
        args_hash: str | None = None
        try:
            args_hash = hashlib.sha256(_canonical(call.arguments).encode()).hexdigest()
        except (TypeError, ValueError):
            args_hash = None
        state = {"attempts": 0, "exception_type": None}

        def finish(
            outcome: str, code: str | None = None, data: dict[str, Any] | None = None
        ) -> ToolResult:
            record = ToolCallRecord(
                tool_name=call.name,
                call_id=call.call_id,
                organisation_id=str(context.organisation_id),
                agent_id=str(context.agent_id),
                agent_version=context.agent_version,
                conversation_id=str(context.conversation_id)
                if context.conversation_id
                else None,
                correlation_id=context.correlation_id,
                outcome=outcome,
                error_code=code,
                exception_type=state["exception_type"],
                risk=tool.spec.risk if tool else None,
                integration_type=tool.spec.integration_type if tool else None,
                attempts=state["attempts"],
                duration_ms=int((time.perf_counter() - started) * 1000),
                args_sha256=args_hash,
            )
            return ToolResult(
                ok=code is None,
                call_id=call.call_id,
                data=data,
                error_code=code,
                error_message=ERROR_MESSAGES[code] if code else None,
                record=record,
            )

        if tool is None:
            return finish("denied", "unknown_tool")
        spec = tool.spec
        if spec.risk == RISK_DESTRUCTIVE:
            return finish("denied", "unsafe_operation")
        if spec.required_capability not in context.allowed_capabilities:
            return finish("denied", "permission_denied")
        if spec.risk == RISK_WRITE:
            return finish("denied", "approval_required")
        if spec.risk == RISK_INTERNAL_WRITE and context.conversation_id is None:
            return finish("denied", "permission_denied")

        try:
            serialised = _canonical(call.arguments)
        except (TypeError, ValueError):
            return finish("error", "invalid_input")
        if len(serialised.encode()) > MAX_INPUT_BYTES:
            return finish("error", "invalid_input")
        try:
            parsed = spec.input_model.model_validate(call.arguments)
        except ValidationError:
            return finish("error", "invalid_input")

        binding, code = await self._validate(spec, context)
        if code is not None:
            return finish(_outcome(code), code)

        output, code = await self._invoke(tool, context, parsed, state, binding)
        if code is not None:
            return finish(_outcome(code), code)
        return self._validated(spec.output_model, output, finish)

    async def _validate(
        self, spec: ToolSpec, context: ExecutionContext
    ) -> tuple[IntegrationBinding | None, str | None]:
        """Independent re-check (Task 8.09); refuse integration tools without one."""
        if self._validator is None:
            if spec.integration_type is not None:
                return None, "integration_unavailable"
            return None, None
        try:
            binding = await asyncio.wait_for(
                self._validator.validate(spec, context), timeout=spec.timeout_seconds
            )
        except TimeoutError:
            return None, "timeout"
        except ToolValidationError as exc:
            return None, exc.code
        return binding, None

    async def _invoke(
        self,
        tool: Tool,
        context: ExecutionContext,
        parsed: BaseModel,
        state: dict[str, Any],
        binding: IntegrationBinding | None = None,
    ) -> tuple[Any, str | None]:
        spec = tool.spec
        attempts = spec.max_attempts if spec.risk == RISK_READ else 1
        for attempt in range(1, attempts + 1):
            state["attempts"] = attempt
            try:
                call = (
                    tool.run(context, parsed, integration=binding)
                    if spec.integration_type is not None
                    else tool.run(context, parsed)
                )
                output = await asyncio.wait_for(call, timeout=spec.timeout_seconds)
            except TimeoutError:
                return None, "timeout"
            except ToolValidationError as exc:
                state["exception_type"] = type(exc).__name__
                return None, exc.code
            except ToolProviderError as exc:
                state["exception_type"] = type(exc).__name__
                if exc.retryable and attempt < attempts:
                    await asyncio.sleep(self._backoff)
                    continue
                return None, "provider_error"
            except Exception as exc:
                state["exception_type"] = type(exc).__name__
                return None, "internal_error"
            return output, None
        return None, "internal_error"  # pragma: no cover - loop always returns

    @staticmethod
    def _validated(
        output_model: type[BaseModel], output: Any, finish: Any
    ) -> ToolResult:
        if not isinstance(output, output_model) or _has_non_finite(output.model_dump()):
            return finish("error", "invalid_output")
        data = output.model_dump(mode="json")
        try:
            size = len(_canonical(data).encode())
        except (TypeError, ValueError):
            return finish("error", "invalid_output")
        if size > MAX_OUTPUT_BYTES:
            return finish("error", "invalid_output")
        return finish("success", None, data)
