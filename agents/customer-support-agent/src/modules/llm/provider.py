"""Provider-agnostic LLM interface and value types (Task 6.04)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable


@dataclass(frozen=True)
class ToolUse:
    """A tool call the model proposes. Untrusted: validated by the tool gateway."""

    call_id: str
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class ToolResultBlock:
    """The (already rendered, untrusted-wrapped) result of one proposed call."""

    call_id: str
    text: str
    ok: bool


@dataclass(frozen=True)
class LLMMessage:
    role: str
    content: str = ""
    tool_uses: tuple[ToolUse, ...] = ()
    tool_results: tuple[ToolResultBlock, ...] = ()


@dataclass(frozen=True)
class LLMConfig:
    model_id: str
    region: str
    max_output_tokens: int
    temperature: float
    top_p: float
    timeout_seconds: int
    max_retries: int


@dataclass(frozen=True)
class LLMResult:
    text: str
    input_tokens: int
    output_tokens: int
    model_id: str
    stop_reason: str
    tool_uses: tuple[ToolUse, ...] = ()


@runtime_checkable
class LLMProvider(Protocol):
    """A synchronous text-generation provider. Implementations must not block
    the event loop directly; callers run them in a worker thread."""

    def generate(
        self,
        *,
        system: str,
        messages: list[LLMMessage],
        config: LLMConfig,
        tools: Sequence[dict[str, Any]] | None = None,
    ) -> LLMResult: ...
