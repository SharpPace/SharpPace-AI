"""Task 7.06 — tenant-scoped retriever (Appendix J).

The organisation id and knowledge-base ids come from the Django-signed context,
never from the customer message. An empty query or an agent with no knowledge
base retrieves nothing. Hits below the calibrated minimum similarity for the
active model are dropped, and the survivors are labelled S1, S2, ... in order.

The repository and session are faked, so no database or Bedrock call is made.
"""

from __future__ import annotations

from uuid import uuid4

import pytest

from src.modules.knowledge import retrieval as retrieval_mod
from src.modules.knowledge.embeddings.fake import FakeEmbeddingProvider
from src.modules.knowledge.retrieval import Retriever
from src.modules.knowledge.store.repository import SearchHit

MODEL_KEY = "m@1024"


class _FakeSession:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    def begin(self):
        session = self

        class _Begin:
            async def __aenter__(self):
                return session

            async def __aexit__(self, *exc):
                return False

        return _Begin()


def _hit(source_id: str, distance: float, content: str = "body") -> SearchHit:
    return SearchHit(
        chunk_id=1,
        source_id=source_id,
        document_id=None,
        content=content,
        citation={"location": "doc.pdf", "title": "Doc"},
        content_sha256="a" * 64,
        distance=distance,
    )


def _install(monkeypatch, *, hits: list[SearchHit], captured: dict):
    monkeypatch.setattr(retrieval_mod, "_sessionmaker", lambda: lambda: _FakeSession())

    class _FakeRepo:
        def __init__(self, session):
            pass

        async def search(
            self,
            *,
            organisation_id,
            query_vector,
            model_key,
            knowledge_base_ids,
            top_k,
            overfetch,
        ):
            captured.update(
                organisation_id=organisation_id,
                model_key=model_key,
                knowledge_base_ids=knowledge_base_ids,
                query_vector=query_vector,
            )
            return list(hits)

    monkeypatch.setattr(retrieval_mod, "ChunkRepository", _FakeRepo)


def _retriever(min_score: float = 0.0) -> Retriever:
    return Retriever(
        embedding_provider=FakeEmbeddingProvider(),
        top_k=6,
        overfetch=4,
        min_score_by_model={MODEL_KEY: min_score},
    )


@pytest.mark.unit
@pytest.mark.security
async def test_uses_signed_context_org(monkeypatch):
    captured: dict = {}
    _install(monkeypatch, hits=[_hit("src-1", 0.1)], captured=captured)
    org, kb = uuid4(), uuid4()

    evidence = await _retriever().retrieve(
        organisation_id=org,
        knowledge_base_ids=[kb],
        model_key=MODEL_KEY,
        query="where is my order",
    )

    assert captured["organisation_id"] == org  # from context, not the message
    assert captured["knowledge_base_ids"] == [kb]
    assert captured["model_key"] == MODEL_KEY
    assert len(captured["query_vector"]) == 1024
    assert evidence[0].label == "S1"


@pytest.mark.unit
async def test_empty_query_returns_no_evidence(monkeypatch):
    captured: dict = {}
    _install(monkeypatch, hits=[_hit("src-1", 0.1)], captured=captured)
    result = await _retriever().retrieve(
        organisation_id=uuid4(),
        knowledge_base_ids=[uuid4()],
        model_key=MODEL_KEY,
        query="   ",
    )
    assert result == []
    assert captured == {}  # search never ran


@pytest.mark.unit
async def test_no_knowledge_base_returns_no_evidence(monkeypatch):
    captured: dict = {}
    _install(monkeypatch, hits=[_hit("src-1", 0.1)], captured=captured)
    result = await _retriever().retrieve(
        organisation_id=uuid4(),
        knowledge_base_ids=[],
        model_key=MODEL_KEY,
        query="hello",
    )
    assert result == []
    assert captured == {}


@pytest.mark.unit
async def test_low_similarity_hits_are_dropped_and_survivors_relabelled(monkeypatch):
    captured: dict = {}
    # similarity = 1 - distance: 0.9 (kept), 0.05 (dropped at min_score 0.5).
    _install(
        monkeypatch, hits=[_hit("near", 0.1), _hit("far", 0.95)], captured=captured
    )
    evidence = await _retriever(min_score=0.5).retrieve(
        organisation_id=uuid4(),
        knowledge_base_ids=[uuid4()],
        model_key=MODEL_KEY,
        query="hi",
    )
    assert [e.label for e in evidence] == ["S1"]
    assert evidence[0].source_id == "near"


@pytest.mark.unit
async def test_surviving_hits_are_labelled_in_order(monkeypatch):
    captured: dict = {}
    _install(monkeypatch, hits=[_hit("a", 0.1), _hit("b", 0.2)], captured=captured)
    evidence = await _retriever().retrieve(
        organisation_id=uuid4(),
        knowledge_base_ids=[uuid4()],
        model_key=MODEL_KEY,
        query="hi",
    )
    assert [e.label for e in evidence] == ["S1", "S2"]
    assert [e.source_id for e in evidence] == ["a", "b"]
