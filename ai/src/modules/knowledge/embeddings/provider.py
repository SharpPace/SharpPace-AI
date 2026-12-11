"""Embedding provider protocol and result type (Task 7.05, RR-B)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable


@dataclass(frozen=True, slots=True)
class EmbeddingResult:
    vector: list[float]
    input_tokens: int


class EmbeddingProviderError(Exception):
    """An embedding call failed. `retryable` tells the pipeline whether to retry."""

    def __init__(self, message: str, *, retryable: bool) -> None:
        super().__init__(message)
        self.retryable = retryable


@runtime_checkable
class EmbeddingProvider(Protocol):
    @property
    def model_key(self) -> str:
        """Stable identity `model_id@dimension`, stored on every embedding row."""
        ...

    @property
    def dimension(self) -> int: ...

    async def embed_text(self, text: str) -> EmbeddingResult: ...

    async def embed_batch(self, texts: list[str]) -> list[EmbeddingResult]: ...
