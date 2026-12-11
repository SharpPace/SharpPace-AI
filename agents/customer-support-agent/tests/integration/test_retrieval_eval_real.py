"""Task 7.07 — nightly semantic retrieval eval against Bedrock (§9 matrix).

This is the real counterpart to the deterministic CI gate: it embeds the golden
corpus and queries with Bedrock Titan and measures recall@3 on the natural
paraphrases, where only approximate recall is expected. It is non-deterministic
and needs AWS, so it never runs in the default suite — set `AI_RUN_REAL_EVAL=1`
(with AWS credentials and the Compose Postgres) to run it nightly.

It reuses the same `write_corpus` / `recall_at_k` helpers the CI gate exercises,
so only the provider (Bedrock, not the fake) and the query text (paraphrase, not
exact) differ. Answer quality itself stays a human review (PRD.md §14).

The pass threshold is a calibration decision, not a fixed engineering constant:
it defaults conservatively and is overridable via env. It is the sibling of the
per-model `retrieval_min_score_by_model` calibration the owner must set when a new
embedding model is introduced (P7-OD8).
"""

from __future__ import annotations

import os
import uuid

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.modules.knowledge import retrieval as retrieval_mod
from src.modules.knowledge.retrieval import Retriever
from tests.integration.golden_corpus import recall_at_k, write_corpus

pytestmark = [
    pytest.mark.integration,
    pytest.mark.slow,
    pytest.mark.skipif(
        not os.environ.get("AI_RUN_REAL_EVAL"),
        reason="set AI_RUN_REAL_EVAL (with AWS creds) to run the nightly Bedrock eval",
    ),
]

MIN_RECALL_AT_3 = float(os.environ.get("AI_REAL_EVAL_MIN_RECALL_AT_3", "0.8"))


def _bedrock_provider():
    import boto3

    from src.infrastructure.config import get_settings
    from src.modules.knowledge.embeddings.bedrock import BedrockTitanEmbeddingProvider

    settings = get_settings()
    client = boto3.client("bedrock-runtime", region_name=settings.bedrock_region)
    return BedrockTitanEmbeddingProvider(
        client=client,
        model_id=settings.embedding_model_id,
        dimension=settings.embedding_dimension,
        concurrency=settings.embed_concurrency,
    )


async def test_golden_set_recall_at_3_meets_threshold(
    db_engine, db_session, monkeypatch
):
    org, kb = str(uuid.uuid4()), str(uuid.uuid4())
    provider = _bedrock_provider()
    model_key = provider.model_key
    await write_corpus(
        db_session,
        provider=provider,
        organisation_id=org,
        knowledge_base_id=kb,
        model_key=model_key,
    )
    maker = async_sessionmaker(db_engine, expire_on_commit=False, class_=AsyncSession)
    monkeypatch.setattr(retrieval_mod, "_sessionmaker", lambda: maker)
    retriever = Retriever(
        embedding_provider=provider,
        top_k=6,
        overfetch=8,
        min_score_by_model={model_key: 0.0},
    )
    recall = await recall_at_k(
        retriever,
        organisation_id=org,
        knowledge_base_id=kb,
        model_key=model_key,
        use_paraphrase=True,
        k=3,
    )
    assert recall >= MIN_RECALL_AT_3, f"recall@3 {recall:.3f} < {MIN_RECALL_AT_3}"
