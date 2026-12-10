"""Provider-agnostic LLM interface and value types (Task 6.04)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable


@dataclass(frozen=True)
class LLMMessage:
    role: str
    content: str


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


@runtime_checkable
class LLMProvider(Protocol):
    """A synchronous text-generation provider. Implementations must not block
    the event loop directly; callers run them in a worker thread."""

    def generate(
        self, *, system: str, messages: list[LLMMessage], config: LLMConfig
    ) -> LLMResult: ...
