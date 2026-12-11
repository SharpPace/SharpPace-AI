"""Task 7.07 — retrieval-quality release gate (CI, Appendix F / §9 matrix).

Deterministic, DB-backed, no AWS. Three gates:

* the lexical `content_tsv` GIN index is present (SKU/code fallback, P7-OD7);
* the HNSW vector index is actually chosen by the planner once the table holds
  at least 10,000 embeddings (not merely defined);
* the curated e-commerce golden set retrieves the right chunk — recall@1 is
  exactly 1.0 with the deterministic embedder, so a regression in the retrieve
  path (ANN search, min-score filter, dedup, per-doc cap, top_k, labelling)
  fails the build.

The cross-tenant isolation release gate (RR-A, including the RLS-alone case)
lives in `test_repository_isolation.py` and is not duplicated here.

The ≥10k EXPLAIN gate inserts 10,000 rows, so it is marked `slow` and runs only
when `AI_RUN_HNSW_GATE` is set, keeping the default suite fast; the CI/nightly
gate sets that flag.
"""

from __future__ import annotations

import os
import uuid

import pytest
from sqlalchemy import insert, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.modules.knowledge import retrieval as retrieval_mod
from src.modules.knowledge.embeddings.fake import FakeEmbeddingProvider
from src.modules.knowledge.retrieval import Retriever
from src.modules.knowledge.store.models import ChunkEmbedding, KnowledgeChunk
from tests.integration.golden_corpus import CORPUS, _sha, recall_at_k, write_corpus

pytestmark = pytest.mark.integration

HNSW_GATE = os.environ.get("AI_RUN_HNSW_GATE")


async def test_content_tsv_gin_index_present(db_engine):
    """The lexical fallback needs a GIN index on the generated tsvector column."""
    async with db_engine.begin() as conn:
        row = (
            await conn.execute(
                text(
                    "SELECT indexdef FROM pg_indexes "
                    "WHERE indexname = 'ix_knowledge_chunk_tsv'"
                )
            )
        ).first()
    assert row is not None, "ix_knowledge_chunk_tsv is missing"
    definition = row[0].lower()
    assert "gin" in definition
    assert "content_tsv" in definition


@pytest.mark.skipif(
    not HNSW_GATE, reason="set AI_RUN_HNSW_GATE to run the 10k EXPLAIN gate"
)
@pytest.mark.slow
async def test_hnsw_index_used_on_10k_rows(db_engine):
    """With >=10,000 embeddings the planner chooses the HNSW index for the
    tenant-scoped nearest-neighbour query (P7-OD7)."""
    org, kb, src = str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())
    provider = FakeEmbeddingProvider()
    model_key = provider.model_key
    n = 10_000
    batch = 1_000

    contents = [f"catalogue entry {i} widget sku-{i:05d}" for i in range(n)]
    chunk_dicts = [
        {
            "organisation_id": org,
            "knowledge_base_id": kb,
            "source_id": src,
            "document_id": src,
            "processing_version": 1,
            "chunk_index": i,
            "content": contents[i],
            "content_sha256": _sha(contents[i]),
            "token_count": 4,
        }
        for i in range(n)
    ]

    async with db_engine.begin() as conn:
        for start in range(0, n, batch):
            await conn.execute(
                insert(KnowledgeChunk), chunk_dicts[start : start + batch]
            )

    async with db_engine.connect() as conn:
        rows = (
            await conn.execute(
                select(KnowledgeChunk.id, KnowledgeChunk.chunk_index)
                .where(KnowledgeChunk.source_id == src)
                .order_by(KnowledgeChunk.chunk_index)
            )
        ).all()
    id_by_index = {index: chunk_id for chunk_id, index in rows}

    async with db_engine.begin() as conn:
        for start in range(0, n, batch):
            embedding_rows = []
            for i in range(start, min(start + batch, n)):
                embedded = await provider.embed_text(contents[i])
                embedding_rows.append(
                    {
                        "chunk_id": id_by_index[i],
                        "organisation_id": org,
                        "knowledge_base_id": kb,
                        "model_key": model_key,
                        "embedding": embedded.vector,
                    }
                )
            await conn.execute(insert(ChunkEmbedding).values(embedding_rows))

    async with db_engine.begin() as conn:
        await conn.execute(text("ANALYZE knowledge_chunk"))
        await conn.execute(text("ANALYZE chunk_embedding"))

    query_vector = (await provider.embed_text(contents[42])).vector
    vector_literal = "[" + ",".join(f"{value:.6f}" for value in query_vector) + "]"
    bind = {"mk": model_key, "org": org, "kb": kb, "qv": vector_literal}
    search_sql = (
        "EXPLAIN SELECT kc.id FROM knowledge_chunk kc "
        "JOIN chunk_embedding ce ON ce.chunk_id = kc.id AND ce.model_key = :mk "
        "WHERE kc.organisation_id = :org AND ce.organisation_id = :org "
        "AND kc.knowledge_base_id = :kb AND ce.knowledge_base_id = :kb "
        "ORDER BY ce.embedding <=> CAST(:qv AS vector) LIMIT 24"
    )

    async with db_engine.begin() as conn:
        await conn.execute(text("SET LOCAL hnsw.ef_search = 80"))
        await conn.execute(text("SET LOCAL hnsw.iterative_scan = relaxed_order"))
        plan_rows = (await conn.execute(text(search_sql), bind)).all()
    plan = "\n".join(line for (line,) in plan_rows)
    assert "ix_chunk_embedding_hnsw" in plan, plan


async def _golden_retriever(db_engine, provider, monkeypatch, *, min_score=0.2):
    maker = async_sessionmaker(db_engine, expire_on_commit=False, class_=AsyncSession)
    monkeypatch.setattr(retrieval_mod, "_sessionmaker", lambda: maker)
    return Retriever(
        embedding_provider=provider,
        top_k=6,
        overfetch=8,
        min_score_by_model={provider.model_key: min_score},
    )


async def test_golden_set_is_curated_e_commerce_set():
    """The curated set stays in the 25-30 range the quality gate calls for."""
    topics = [case.topic for case in CORPUS]
    assert 25 <= len(CORPUS) <= 30
    assert len(set(topics)) == len(topics)  # every topic unique


async def test_golden_set_recall_at_1_is_perfect(db_engine, db_session, monkeypatch):
    """Every golden query retrieves its own chunk at rank 1 (deterministic)."""
    org, kb = str(uuid.uuid4()), str(uuid.uuid4())
    provider = FakeEmbeddingProvider()
    model_key = provider.model_key
    await write_corpus(
        db_session,
        provider=provider,
        organisation_id=org,
        knowledge_base_id=kb,
        model_key=model_key,
    )
    retriever = await _golden_retriever(db_engine, provider, monkeypatch)
    recall = await recall_at_k(
        retriever,
        organisation_id=org,
        knowledge_base_id=kb,
        model_key=model_key,
        use_paraphrase=False,
        k=1,
    )
    assert recall == 1.0


async def test_golden_query_returns_its_own_topic_not_a_distractor(
    db_engine, db_session, monkeypatch
):
    """A topic query ranks its own chunk first, above an unrelated topic."""
    org, kb = str(uuid.uuid4()), str(uuid.uuid4())
    provider = FakeEmbeddingProvider()
    model_key = provider.model_key
    await write_corpus(
        db_session,
        provider=provider,
        organisation_id=org,
        knowledge_base_id=kb,
        model_key=model_key,
    )
    retriever = await _golden_retriever(db_engine, provider, monkeypatch)
    cases = {case.topic: case for case in CORPUS}
    evidence = await retriever.retrieve(
        organisation_id=org,
        knowledge_base_ids=[kb],
        model_key=model_key,
        query=cases["refund_time"].content,
    )
    assert evidence[0].title == "refund_time"
    assert "returns_window" not in [e.title for e in evidence[:1]]
