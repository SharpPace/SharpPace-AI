"""Task 7.05 — embedding providers (Appendix H).

The Bedrock Titan V2 adapter sends the verified request body, returns the
vector and the provider's token count, maps `ClientError`/`BotoCoreError` to a
retryable-or-not `EmbeddingProviderError`, guards the returned dimension, and
bounds concurrency with a semaphore. `FakeEmbeddingProvider` is the CI stand-in
and must match the protocol byte-for-byte in shape and behaviour.

The Bedrock client is a local fake: no AWS account, network, or credentials are
touched.
"""

from __future__ import annotations

import json
import threading
import time

import pytest
from botocore.exceptions import BotoCoreError, ClientError

from src.modules.knowledge.embeddings.bedrock import BedrockTitanEmbeddingProvider
from src.modules.knowledge.embeddings.fake import FakeEmbeddingProvider
from src.modules.knowledge.embeddings.provider import (
    EmbeddingProvider,
    EmbeddingProviderError,
    EmbeddingResult,
)


class _Body:
    def __init__(self, data: bytes) -> None:
        self._data = data

    def read(self) -> bytes:
        return self._data


class FakeBedrockClient:
    def __init__(
        self, *, embedding=None, token_count: int = 7, exc: Exception | None = None
    ):
        self.calls: list[dict] = []
        self._embedding = embedding
        self._token_count = token_count
        self._exc = exc

    def invoke_model(self, *, body, modelId, accept, contentType):
        self.calls.append(
            {
                "body": body,
                "modelId": modelId,
                "accept": accept,
                "contentType": contentType,
            }
        )
        if self._exc is not None:
            raise self._exc
        payload = {
            "embedding": self._embedding,
            "inputTextTokenCount": self._token_count,
        }
        return {"body": _Body(json.dumps(payload).encode())}


def _client_error(code: str) -> ClientError:
    return ClientError({"Error": {"Code": code, "Message": "x"}}, "InvokeModel")


def _provider(client, *, dimension: int = 1024, concurrency: int = 8):
    return BedrockTitanEmbeddingProvider(
        client=client,
        model_id="amazon.titan-embed-text-v2:0",
        dimension=dimension,
        concurrency=concurrency,
    )


# --- Bedrock adapter ----------------------------------------------------------


@pytest.mark.unit
async def test_sends_titan_v2_request_body_and_returns_vector_and_tokens():
    client = FakeBedrockClient(embedding=[0.5] * 1024, token_count=42)
    provider = _provider(client)

    result = await provider.embed_text("hello")

    assert isinstance(result, EmbeddingResult)
    assert len(result.vector) == 1024
    assert result.input_tokens == 42
    sent = json.loads(client.calls[0]["body"])
    assert sent == {
        "inputText": "hello",
        "dimensions": 1024,
        "normalize": True,
        "embeddingTypes": ["float"],
    }
    assert client.calls[0]["modelId"] == "amazon.titan-embed-text-v2:0"


@pytest.mark.unit
def test_model_key_is_model_id_at_dimension():
    provider = _provider(FakeBedrockClient(), dimension=512)
    assert provider.model_key == "amazon.titan-embed-text-v2:0@512"
    assert provider.dimension == 512


@pytest.mark.unit
def test_invalid_dimension_is_rejected():
    with pytest.raises(ValueError):
        _provider(FakeBedrockClient(), dimension=777)


@pytest.mark.unit
async def test_empty_text_is_rejected_without_calling_bedrock():
    client = FakeBedrockClient(embedding=[0.0] * 1024)
    provider = _provider(client)
    with pytest.raises(EmbeddingProviderError) as exc:
        await provider.embed_text("   ")
    assert exc.value.retryable is False
    assert client.calls == []


@pytest.mark.unit
async def test_throttling_client_error_is_retryable():
    provider = _provider(FakeBedrockClient(exc=_client_error("ThrottlingException")))
    with pytest.raises(EmbeddingProviderError) as exc:
        await provider.embed_text("hello")
    assert exc.value.retryable is True


@pytest.mark.unit
async def test_validation_client_error_is_terminal():
    provider = _provider(FakeBedrockClient(exc=_client_error("ValidationException")))
    with pytest.raises(EmbeddingProviderError) as exc:
        await provider.embed_text("hello")
    assert exc.value.retryable is False


@pytest.mark.unit
async def test_botocore_transport_error_is_retryable():
    provider = _provider(FakeBedrockClient(exc=BotoCoreError()))
    with pytest.raises(EmbeddingProviderError) as exc:
        await provider.embed_text("hello")
    assert exc.value.retryable is True


@pytest.mark.unit
@pytest.mark.security
async def test_wrong_dimension_response_is_terminal():
    """A response whose vector length differs from the dimension is refused."""
    provider = _provider(FakeBedrockClient(embedding=[0.1] * 1023), dimension=1024)
    with pytest.raises(EmbeddingProviderError) as exc:
        await provider.embed_text("hello")
    assert exc.value.retryable is False


@pytest.mark.unit
async def test_non_list_embedding_response_is_terminal():
    provider = _provider(FakeBedrockClient(embedding="not-a-list"))
    with pytest.raises(EmbeddingProviderError) as exc:
        await provider.embed_text("hello")
    assert exc.value.retryable is False


@pytest.mark.unit
async def test_embed_batch_empty_returns_empty():
    provider = _provider(FakeBedrockClient(embedding=[0.0] * 1024))
    assert await provider.embed_batch([]) == []


@pytest.mark.unit
async def test_embed_batch_bounded_by_concurrency():
    """No more than `concurrency` provider calls run at once."""

    lock = threading.Lock()
    state = {"active": 0, "max": 0}

    class ConcurrencyClient:
        def invoke_model(self, *, body, modelId, accept, contentType):
            with lock:
                state["active"] += 1
                state["max"] = max(state["max"], state["active"])
            time.sleep(0.02)
            with lock:
                state["active"] -= 1
            return {
                "body": _Body(
                    json.dumps(
                        {"embedding": [0.0] * 1024, "inputTextTokenCount": 1}
                    ).encode()
                )
            }

    provider = _provider(ConcurrencyClient(), concurrency=2)
    results = await provider.embed_batch([f"text {i}" for i in range(10)])

    assert len(results) == 10
    assert state["max"] <= 2


# --- FakeEmbeddingProvider parity --------------------------------------------


@pytest.mark.unit
def test_fake_provider_satisfies_the_protocol():
    assert isinstance(FakeEmbeddingProvider(), EmbeddingProvider)


@pytest.mark.unit
def test_fake_provider_model_key_and_dimension():
    provider = FakeEmbeddingProvider(dimension=256)
    assert provider.model_key == "fake-embed@256"
    assert provider.dimension == 256


@pytest.mark.unit
async def test_fake_provider_is_deterministic_and_normalised():
    provider = FakeEmbeddingProvider(dimension=1024)
    a = await provider.embed_text("same text")
    b = await provider.embed_text("same text")
    assert a.vector == b.vector
    assert len(a.vector) == 1024
    norm = sum(v * v for v in a.vector) ** 0.5
    assert abs(norm - 1.0) < 1e-9
    assert a.input_tokens == len("same text") // 4


@pytest.mark.unit
async def test_fake_provider_distinct_text_distinct_vector():
    provider = FakeEmbeddingProvider()
    a = await provider.embed_text("alpha")
    b = await provider.embed_text("bravo")
    assert a.vector != b.vector


@pytest.mark.unit
async def test_fake_provider_rejects_empty_text():
    provider = FakeEmbeddingProvider()
    with pytest.raises(EmbeddingProviderError) as exc:
        await provider.embed_text("")
    assert exc.value.retryable is False


@pytest.mark.unit
async def test_fake_provider_batch_parallels_inputs():
    provider = FakeEmbeddingProvider()
    results = await provider.embed_batch(["one", "two", "three"])
    assert len(results) == 3
    assert all(len(r.vector) == 1024 for r in results)
