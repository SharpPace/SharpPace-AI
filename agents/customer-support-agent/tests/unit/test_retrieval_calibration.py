"""Task 7.07 — per-model retrieval calibration gate (P7-OD8, §2.2 step 3, §2.3).

Calibrated minimum similarity is held per embedding model in
`retrieval_min_score_by_model` (loaded from settings). Retrieval must refuse to
serve for a model_key that has no calibrated threshold: a silently wrong
threshold would return wrong or no evidence, so the request fails closed before
any embedding or database call is made.

These tests describe the behaviour the owner-incorporated implementation must
provide. The names used here are the proposed ones:
  * settings field `retrieval_min_score_by_model: dict[str, float]`
    (env `AI_RETRIEVAL_MIN_SCORE_BY_MODEL`, JSON object, values in [0, 1]);
  * `Retriever(..., min_score_by_model=...)` replacing the single `min_score`;
  * `RetrievalNotCalibratedError` raised before any work when the key is absent.

The retriever tests fake the session and repository, so no database or AWS call
is made; they check that the refusal happens before either is touched.
"""

from __future__ import annotations

import json
from uuid import uuid4

import pytest
from pydantic import ValidationError

from src.infrastructure.config import Settings
from src.modules.knowledge import retrieval as retrieval_mod
from src.modules.knowledge.embeddings.fake import FakeEmbeddingProvider
from src.modules.knowledge.retrieval import Retriever
from src.modules.knowledge.store.repository import SearchHit

MODEL_KEY = "fake-embed@1024"  # FakeEmbeddingProvider().model_key


def _hit(distance: float, label: str) -> SearchHit:
    return SearchHit(
        chunk_id=1,
        source_id=label,
        document_id=None,
        content=label,
        citation={"location": "doc.pdf", "title": label},
        content_sha256="b" * 64,
        distance=distance,
    )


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


def _install(monkeypatch, *, hits: list[SearchHit], touched: list[str]):
    """Record every DB touch so a refusal can be shown to make none."""

    def _session_factory():
        touched.append("session")
        return lambda: _FakeSession()

    monkeypatch.setattr(retrieval_mod, "_sessionmaker", _session_factory)

    class _FakeRepo:
        def __init__(self, session):
            pass

        async def search(self, **kwargs):
            touched.append("search")
            return list(hits)

    monkeypatch.setattr(retrieval_mod, "ChunkRepository", _FakeRepo)


def _retriever(min_score_by_model: dict[str, float]) -> Retriever:
    return Retriever(
        embedding_provider=FakeEmbeddingProvider(),
        top_k=6,
        overfetch=4,
        min_score_by_model=min_score_by_model,
    )


# --- Settings ----------------------------------------------------------------


@pytest.mark.unit
def test_calibration_map_defaults_to_empty():
    """No model is calibrated by default, so nothing is served until configured."""
    s = Settings(
        internal_token="env-token-value-abcdef0123456789",
        bedrock_model_id="x",
        bedrock_region="eu-west-2",
    )
    assert s.retrieval_min_score_by_model == {}


@pytest.mark.unit
def test_calibration_map_loads_from_env_json(monkeypatch):
    monkeypatch.setenv("AI_INTERNAL_TOKEN", "env-token-value-abcdef0123456789")
    monkeypatch.setenv("AI_BEDROCK_MODEL_ID", "x")
    monkeypatch.setenv("AI_BEDROCK_REGION", "eu-west-2")
    monkeypatch.setenv(
        "AI_RETRIEVAL_MIN_SCORE_BY_MODEL",
        json.dumps({"amazon.titan-embed-text-v2:0@1024": 0.35}),
    )
    s = Settings()
    assert s.retrieval_min_score_by_model == {"amazon.titan-embed-text-v2:0@1024": 0.35}


@pytest.mark.unit
@pytest.mark.security
@pytest.mark.parametrize("bad", [-0.1, 1.5])
def test_calibration_value_outside_unit_interval_is_rejected(bad):
    with pytest.raises(ValidationError):
        Settings(
            internal_token="env-token-value-abcdef0123456789",
            bedrock_model_id="x",
            bedrock_region="eu-west-2",
            retrieval_min_score_by_model={MODEL_KEY: bad},
        )


# --- Retriever: refuse to serve without a calibrated threshold -----------------


@pytest.mark.unit
@pytest.mark.security
async def test_uncalibrated_model_refuses_before_any_work(monkeypatch):
    """A model_key with no calibrated threshold raises, and nothing else runs."""
    from src.modules.knowledge.retrieval import RetrievalNotCalibratedError

    touched: list[str] = []
    _install(monkeypatch, hits=[_hit(0.1, "a")], touched=touched)
    with pytest.raises(RetrievalNotCalibratedError):
        await _retriever({"other-model@1024": 0.3}).retrieve(
            organisation_id=uuid4(),
            knowledge_base_ids=[uuid4()],
            model_key=MODEL_KEY,
            query="where is my order",
        )
    assert touched == []  # no session opened, no search run


@pytest.mark.unit
@pytest.mark.security
async def test_empty_calibration_map_refuses_every_serving_request(monkeypatch):
    from src.modules.knowledge.retrieval import RetrievalNotCalibratedError

    touched: list[str] = []
    _install(monkeypatch, hits=[_hit(0.1, "a")], touched=touched)
    with pytest.raises(RetrievalNotCalibratedError):
        await _retriever({}).retrieve(
            organisation_id=uuid4(),
            knowledge_base_ids=[uuid4()],
            model_key=MODEL_KEY,
            query="hello",
        )
    assert touched == []


# --- Retriever: the calibrated threshold for the active model is applied --------


@pytest.mark.unit
async def test_calibrated_threshold_for_active_model_filters_hits(monkeypatch):
    """Similarity = 1 - distance. At threshold 0.5, a 0.2-similarity hit drops."""
    touched: list[str] = []
    _install(
        monkeypatch,
        hits=[_hit(0.1, "near"), _hit(0.8, "far")],  # similarities 0.9 and 0.2
        touched=touched,
    )
    evidence = await _retriever({MODEL_KEY: 0.5}).retrieve(
        organisation_id=uuid4(),
        knowledge_base_ids=[uuid4()],
        model_key=MODEL_KEY,
        query="hello",
    )
    assert [e.source_id for e in evidence] == ["near"]
    assert [e.label for e in evidence] == ["S1"]


@pytest.mark.unit
async def test_threshold_is_per_model_not_global(monkeypatch):
    """Two models calibrated differently filter the same hits differently."""
    hits = [_hit(0.6, "middling")]  # similarity 0.4
    touched: list[str] = []
    _install(monkeypatch, hits=hits, touched=touched)

    strict = await _retriever({MODEL_KEY: 0.5}).retrieve(
        organisation_id=uuid4(),
        knowledge_base_ids=[uuid4()],
        model_key=MODEL_KEY,
        query="hello",
    )
    lenient = await _retriever({MODEL_KEY: 0.3}).retrieve(
        organisation_id=uuid4(),
        knowledge_base_ids=[uuid4()],
        model_key=MODEL_KEY,
        query="hello",
    )
    assert strict == []
    assert [e.source_id for e in lenient] == ["middling"]
