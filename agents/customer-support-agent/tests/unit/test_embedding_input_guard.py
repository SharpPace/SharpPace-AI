"""Task 7.05 input guard: refuse oversize text before any Bedrock call (RED).

Written before the change (CLAUDE.md section 4, step 4). Owner review of 7.05 found
`bedrock.MAX_INPUT_TOKENS = 8192` defined but unused, so nothing stops oversize
input before it is sent.

Decision recorded here (owner: "do the best you recommend"): the guard uses the same
estimate as the chunker, len(text) // TOKEN_CHARS, against MAX_INPUT_TOKENS. The
limit is therefore MAX_INPUT_TOKENS * TOKEN_CHARS characters. The refusal is terminal
(not retryable) and happens before any provider call.

Expected RED reason before the change: the over-limit text is sent to the fake
client (calls == 1) and no EmbeddingProviderError is raised.
"""

import io
import json

import pytest

from src.modules.knowledge.embeddings.bedrock import (
    MAX_INPUT_TOKENS,
    BedrockTitanEmbeddingProvider,
)
from src.modules.knowledge.embeddings.provider import EmbeddingProviderError
from src.modules.knowledge.ingestion.chunk import TOKEN_CHARS

MODEL = "amazon.titan-embed-text-v2:0"
LIMIT_CHARS = MAX_INPUT_TOKENS * TOKEN_CHARS


class _FakeBedrockClient:
    def __init__(self):
        self.calls = 0

    def invoke_model(self, *, body, modelId, accept, contentType):
        self.calls += 1
        vector = [0.0] * 1024
        vector[0] = 1.0
        payload = {"embedding": vector, "inputTextTokenCount": 3}
        return {"body": io.BytesIO(json.dumps(payload).encode())}


def _provider(client):
    return BedrockTitanEmbeddingProvider(client=client, model_id=MODEL, dimension=1024)


async def test_text_over_the_input_ceiling_is_refused_before_any_call():
    client = _FakeBedrockClient()

    with pytest.raises(EmbeddingProviderError) as refused:
        await _provider(client).embed_text("a" * (LIMIT_CHARS + 1))

    assert refused.value.retryable is False
    assert client.calls == 0


async def test_text_at_the_input_ceiling_is_sent():
    client = _FakeBedrockClient()

    result = await _provider(client).embed_text("a" * LIMIT_CHARS)

    assert client.calls == 1
    assert len(result.vector) == 1024
