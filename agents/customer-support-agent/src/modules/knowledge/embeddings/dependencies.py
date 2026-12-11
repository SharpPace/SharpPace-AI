"""Embedding-provider factory (Task 7.05).

Process-cached and built from settings. Used by the Celery worker, which has no
FastAPI app.state, and by a FastAPI dependency that wraps it for retrieval.
"""

from __future__ import annotations

from functools import lru_cache

from src.infrastructure.config import get_settings
from src.modules.knowledge.embeddings.bedrock import BedrockTitanEmbeddingProvider
from src.modules.knowledge.embeddings.fake import FakeEmbeddingProvider
from src.modules.knowledge.embeddings.provider import EmbeddingProvider


@lru_cache(maxsize=1)
def get_embedding_provider() -> EmbeddingProvider:
    settings = get_settings()
    if settings.embedding_provider == "fake":
        return FakeEmbeddingProvider(dimension=settings.embedding_dimension)
    import boto3  # noqa: PLC0415

    client = boto3.client("bedrock-runtime", region_name=settings.bedrock_region)
    return BedrockTitanEmbeddingProvider(
        client=client,
        model_id=settings.embedding_model_id,
        dimension=settings.embedding_dimension,
        concurrency=settings.embed_concurrency,
    )
