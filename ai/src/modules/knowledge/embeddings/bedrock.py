"""Amazon Bedrock Titan Text Embeddings V2 adapter (Task 7.05, P7-D1).

Verified request/response via aws-mcp:
    body     = {"inputText": str, "dimensions": 1024|512|256,
                "normalize": true, "embeddingTypes": ["float"]}
    response = {"embedding": [float, ...], "inputTextTokenCount": int}

boto3 is synchronous, so calls are offloaded with asyncio.to_thread. Batch
embedding is bounded by a semaphore to avoid provider throttling (guide-09).
Input longer than the model's ceiling is refused before any provider call.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

from src.modules.knowledge.embeddings.provider import (
    EmbeddingProvider,
    EmbeddingProviderError,
    EmbeddingResult,
)
from src.modules.knowledge.tokens import TOKEN_CHARS

MAX_INPUT_TOKENS = 8_192  # Titan V2 input ceiling
MAX_INPUT_CHARS = MAX_INPUT_TOKENS * TOKEN_CHARS

# Error classes treated as retryable (throttling, transient service faults).
_RETRYABLE_ERROR_CODES = frozenset(
    {
        "ThrottlingException",
        "ServiceUnavailableException",
        "ModelTimeoutException",
        "InternalServerException",
        "ServiceQuotaExceededException",
    }
)


class BedrockTitanEmbeddingProvider(EmbeddingProvider):
    def __init__(
        self,
        *,
        client: Any,
        model_id: str,
        dimension: int,
        concurrency: int = 8,
    ) -> None:
        if dimension not in (256, 512, 1024):
            raise ValueError("Titan V2 supports dimensions 256, 512, or 1024")
        self._client = client
        self._model_id = model_id
        self._dimension = dimension
        self._semaphore = asyncio.Semaphore(concurrency)

    @property
    def model_key(self) -> str:
        return f"{self._model_id}@{self._dimension}"

    @property
    def dimension(self) -> int:
        return self._dimension

    def _invoke(self, text: str) -> EmbeddingResult:
        from botocore.exceptions import BotoCoreError, ClientError  # noqa: PLC0415

        body = json.dumps(
            {
                "inputText": text,
                "dimensions": self._dimension,
                "normalize": True,
                "embeddingTypes": ["float"],
            }
        )
        try:
            response = self._client.invoke_model(
                body=body,
                modelId=self._model_id,
                accept="application/json",
                contentType="application/json",
            )
            payload = json.loads(response["body"].read())
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code", "")
            raise EmbeddingProviderError(
                f"Bedrock error: {code or 'unknown'}",
                retryable=code in _RETRYABLE_ERROR_CODES,
            ) from exc
        except BotoCoreError as exc:
            raise EmbeddingProviderError(
                "Bedrock transport error", retryable=True
            ) from exc

        vector = payload.get("embedding")
        if not isinstance(vector, list) or len(vector) != self._dimension:
            raise EmbeddingProviderError(
                "Bedrock returned an unexpected embedding shape", retryable=False
            )
        return EmbeddingResult(
            vector=[float(x) for x in vector],
            input_tokens=int(payload.get("inputTextTokenCount", 0)),
        )

    async def embed_text(self, text: str) -> EmbeddingResult:
        if not text or not text.strip():
            raise EmbeddingProviderError("cannot embed empty text", retryable=False)
        if len(text) > MAX_INPUT_CHARS:
            raise EmbeddingProviderError(
                "input exceeds the embedding model's token limit", retryable=False
            )
        async with self._semaphore:
            return await asyncio.to_thread(self._invoke, text)

    async def embed_batch(self, texts: list[str]) -> list[EmbeddingResult]:
        if not texts:
            return []
        return list(await asyncio.gather(*(self.embed_text(t) for t in texts)))
