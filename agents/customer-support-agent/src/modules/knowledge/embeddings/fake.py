"""Deterministic embedding provider for CI (Task 7.05, reviewed §6.3).

Same text always yields the same unit-normalised vector, so retrieval-ranking
tests are reproducible without calling Bedrock. Never used in production.
"""

from __future__ import annotations

import hashlib
import math

from src.modules.knowledge.embeddings.provider import (
    EmbeddingProvider,
    EmbeddingProviderError,
    EmbeddingResult,
)


class FakeEmbeddingProvider(EmbeddingProvider):
    def __init__(self, *, model_id: str = "fake-embed", dimension: int = 1024) -> None:
        self._model_id = model_id
        self._dimension = dimension

    @property
    def model_key(self) -> str:
        return f"{self._model_id}@{self._dimension}"

    @property
    def dimension(self) -> int:
        return self._dimension

    def _vector(self, text: str) -> list[float]:
        raw: list[float] = []
        counter = 0
        while len(raw) < self._dimension:
            digest = hashlib.sha256(f"{text}:{counter}".encode()).digest()
            raw.extend(b / 255.0 for b in digest)
            counter += 1
        values = raw[: self._dimension]
        norm = math.sqrt(sum(v * v for v in values)) or 1.0
        return [v / norm for v in values]

    async def embed_text(self, text: str) -> EmbeddingResult:
        if not text or not text.strip():
            raise EmbeddingProviderError("cannot embed empty text", retryable=False)
        return EmbeddingResult(vector=self._vector(text), input_tokens=len(text) // 4)

    async def embed_batch(self, texts: list[str]) -> list[EmbeddingResult]:
        return [await self.embed_text(t) for t in texts]
