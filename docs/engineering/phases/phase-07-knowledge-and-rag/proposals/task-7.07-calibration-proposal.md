# Task 7.07 — Per-model retrieval calibration gate (P7-OD8) — Proposal

Status: **AWAITING PROJECT-OWNER APPROVAL.** Not implemented in `src/`. Tests are already authored (RED) in `ai/tests/unit/test_retrieval_calibration.py`.

Owner decision recorded: calibrated thresholds live in **settings** (`AI_RETRIEVAL_MIN_SCORE_BY_MODEL`), not in the database.

---

## 1. Scope

Replace the single global `retrieval_min_score` with a per-embedding-model map, `retrieval_min_score_by_model`. Retrieval refuses to serve for any model that has no calibrated threshold, before any embedding or database call. This is the calibration gate from proposal §2.2 step 3 and §2.3.

Out of scope: the Django-side model flip (§2.2 step 4) and the calibration run itself. The calibrated values are set by the owner after running the golden eval.

## 2. Source check (CLAUDE.md §8a)

| Source | What it says | Outcome |
|---|---|---|
| `amos-remote` `list_doc_sources` | Lists `AmosFastapi` at `http://localhost:8000/amos-fastapi-knowledge/llms.txt` (reachable). | Used to locate the FastAPI pack. |
| `amos-remote` `fetch_docs` (`AmosFastapi` llms.txt) | Index of FastAPI conventions: structure, async/DB, testing, API contract, new-project setup. The settings and config pages are under *new project setup*. | Adopted: settings stay one typed `BaseSettings` class with `validation_alias`, and the project's existing `populate_by_name` and `extra="ignore"` config is kept. The fetched index does not change the design. I did not fetch the settings page itself, so I have not verified any Amos-specific settings rule beyond what the project already does. Flagged as a gap. |
| Context7 `/pydantic/pydantic-settings` (pinned `pydantic-settings==2.16.4`, from `requirements/base.txt`) | Complex types (`list`, `set`, `dict`, sub-models) are populated from the env var as a **JSON-encoded string**. Invalid JSON raises `SettingsError`. | Adopted: `AI_RETRIEVAL_MIN_SCORE_BY_MODEL` is a JSON object, which matches the `{}` default in `.env.example`. |
| Context7 `/pydantic/pydantic` (pinned `pydantic==2.14.4`) | Not separately queried. The validator uses the standard `field_validator` already used in `config.py`. | Kept the project's existing pattern; no new pydantic API is introduced. |
| Proposal `phase-07-consolidated-proposal.md` §2.2 step 3, §2.3, P7-OD8 | `retrieval_min_score_by_model: dict[str, float]` from calibrated config; missing key → refuse to serve. | Adopted exactly. |

No Amos or Context7 suggestion here changes an approved decision. No new dependency is added.

## 3. Behaviour

- `Settings.retrieval_min_score_by_model` is a `dict[str, float]`, default `{}`, loaded from `AI_RETRIEVAL_MIN_SCORE_BY_MODEL` as a JSON object. Each value must be in [0, 1].
- `Retriever.retrieve` looks up the threshold for the **active `model_key`** first. If the key is missing it raises `RetrievalNotCalibratedError` **before** the query is embedded and **before** any database session is opened.
- An empty query or an agent with no knowledge base still returns `[]` without the calibration check. This keeps the existing behaviour for those cases.
- The graph's `retrieve` node already catches any exception from `retriever.retrieve` and escalates as `failed` (`error_category="retrieval_error"`, `escalation_reason="failed"`), so an uncalibrated model fails closed to a human, never to an unsourced answer. No change is needed in `nodes.py`.
- The old `retrieval_min_score` field is removed. It has no other use once `Retriever` takes the map.

## 4. Security impact

- Fail-closed: an unset or mistyped model key refuses rather than falling back to a default threshold.
- The threshold map is operator configuration, not customer input. Customer messages cannot change it.
- No secrets are added. The map holds model keys and numbers only.
- Audit: the refusal surfaces as `retrieval_error` in the execution history. The history still carries counts and codes only.

## 5. Database and migrations

None. No schema change, no migration.

## 6. Upgrade note (operator-facing)

If `AI_RETRIEVAL_MIN_SCORE` is set in an existing `.env`, it is now **silently ignored** (`extra="ignore"`). Operators must set `AI_RETRIEVAL_MIN_SCORE_BY_MODEL` before enabling `AI_KNOWLEDGE_ENABLED`. With the shipped default `{}`, enabling knowledge without calibrating refuses every grounded request. This is intended.

## 7. Files

### 7.1 `ai/src/infrastructure/config.py` — full file

```python
"""Typed settings for the AI service, read from AI_* environment variables."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings. Secrets come from the environment / secrets manager."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        populate_by_name=True,
        extra="ignore",
    )

    # Service
    ai_debug: bool = Field(default=False, validation_alias="AI_DEBUG")

    # Internal auth (6.02) — shared HMAC secret, required and non-empty.
    internal_token: SecretStr = Field(validation_alias="AI_INTERNAL_TOKEN")
    context_max_age_seconds: int = Field(
        default=30, ge=1, le=300, validation_alias="AI_CONTEXT_MAX_AGE_SECONDS"
    )
    context_max_future_skew_seconds: int = Field(
        default=5, ge=0, le=60, validation_alias="AI_CONTEXT_MAX_FUTURE_SKEW_SECONDS"
    )
    max_request_body_bytes: int = Field(
        default=131_072,
        ge=1024,
        le=1_048_576,
        validation_alias="AI_MAX_REQUEST_BODY_BYTES",
    )

    # LLM provider (6.04)
    llm_provider: Literal["bedrock"] = Field(
        default="bedrock", validation_alias="AI_LLM_PROVIDER"
    )
    bedrock_model_id: str = Field(min_length=1, validation_alias="AI_BEDROCK_MODEL_ID")
    bedrock_region: str = Field(min_length=1, validation_alias="AI_BEDROCK_REGION")
    llm_max_output_tokens: int = Field(
        default=1024, ge=1, le=8192, validation_alias="AI_LLM_MAX_OUTPUT_TOKENS"
    )
    llm_temperature: float = Field(
        default=0.2, ge=0.0, le=1.0, validation_alias="AI_LLM_TEMPERATURE"
    )
    llm_top_p: float = Field(
        default=0.9, gt=0.0, le=1.0, validation_alias="AI_LLM_TOP_P"
    )
    llm_timeout_seconds: int = Field(
        default=20, ge=1, le=120, validation_alias="AI_LLM_TIMEOUT_SECONDS"
    )
    llm_max_retries: int = Field(
        default=2, ge=0, le=5, validation_alias="AI_LLM_MAX_RETRIES"
    )

    # Graph execution limits (6.05)
    graph_max_generation_attempts: int = Field(
        default=2, ge=1, le=5, validation_alias="AI_GRAPH_MAX_GENERATION_ATTEMPTS"
    )
    graph_recursion_limit: int = Field(
        default=25, ge=5, le=100, validation_alias="AI_GRAPH_RECURSION_LIMIT"
    )

    # --- Knowledge & RAG (Phase 7) ---

    ai_knowledge_enabled: bool = Field(
        default=False, validation_alias="AI_KNOWLEDGE_ENABLED"
    )

    # Core API (signed callbacks back to Django).
    core_api_base_url: str = Field(
        default="http://django:8000", validation_alias="AI_CORE_API_BASE_URL"
    )

    # Celery (Option 1). Optional so Phase 6 tests pass unset (reviewed §6.1, D.5);
    # the worker and nonce store check for None. The Compose env supplies them.
    celery_broker_url: SecretStr | None = Field(
        default=None, validation_alias="AI_CELERY_BROKER_URL"
    )
    knowledge_nonce_redis_url: SecretStr | None = Field(
        default=None, validation_alias="AI_KNOWLEDGE_NONCE_REDIS_URL"
    )

    # Vector store (SQLAlchemy async). Optional; the retriever (J.1) and worker
    # raise a clear error if it is None when they actually need it.
    ai_database_url: SecretStr | None = Field(
        default=None, validation_alias="AI_DATABASE_URL"
    )
    ai_db_pool_size: int = Field(default=5, ge=1, le=50, validation_alias="AI_DB_POOL_SIZE")
    ai_db_max_overflow: int = Field(
        default=5, ge=0, le=50, validation_alias="AI_DB_MAX_OVERFLOW"
    )

    # Embedding provider (P7-D1: Bedrock Titan Text Embeddings V2).
    embedding_provider: Literal["bedrock", "fake"] = Field(
        default="bedrock", validation_alias="AI_EMBEDDING_PROVIDER"
    )
    embedding_model_id: str = Field(
        default="amazon.titan-embed-text-v2:0", validation_alias="AI_EMBEDDING_MODEL_ID"
    )
    # Fallback label only. The AUTHORITATIVE model_key is the KnowledgeBase's
    # `embedding_model_key` (§4 default `amazon.titan-embed-text-v2:0@1024`),
    # carried in the ingestion message and in AgentConfig; stored embeddings and
    # retrieval filters both use that per-KB value, so they always agree.
    embedding_model_key: str = Field(
        default="amazon.titan-embed-text-v2:0@1024", validation_alias="AI_EMBEDDING_MODEL_KEY"
    )
    embedding_dimension: Literal[1024, 512, 256] = Field(
        default=1024, validation_alias="AI_EMBEDDING_DIMENSION"
    )
    embed_concurrency: int = Field(
        default=4, ge=1, le=32, validation_alias="AI_EMBED_CONCURRENCY"
    )
    bedrock_embed_region: str = Field(
        default="us-east-1", validation_alias="AI_BEDROCK_EMBED_REGION"
    )

    # Ingestion limits (defence in depth; Django also enforces).
    ingest_max_document_bytes: int = Field(
        default=25 * 1024 * 1024, ge=1024, validation_alias="AI_INGEST_MAX_DOCUMENT_BYTES"
    )
    ingest_max_pdf_pages: int = Field(
        default=500, ge=1, le=5000, validation_alias="AI_INGEST_MAX_PDF_PAGES"
    )
    ingest_per_request_timeout_s: float = Field(
        default=10.0, gt=0.0, le=120.0, validation_alias="AI_INGEST_REQUEST_TIMEOUT_S"
    )
    chunk_target_tokens: int = Field(
        default=600, ge=64, le=2048, validation_alias="AI_CHUNK_TARGET_TOKENS"
    )
    chunk_overlap_ratio: float = Field(
        default=0.15, ge=0.0, le=0.5, validation_alias="AI_CHUNK_OVERLAP_RATIO"
    )
    embed_token_budget_per_org_per_day: int = Field(
        default=2_000_000, ge=0, validation_alias="AI_EMBED_TOKEN_BUDGET_PER_ORG_PER_DAY"
    )

    # Retrieval.
    retrieval_top_k: int = Field(default=6, ge=1, le=50, validation_alias="AI_RETRIEVAL_TOP_K")
    retrieval_per_doc_cap: int = Field(
        default=2, ge=1, le=10, validation_alias="AI_RETRIEVAL_PER_DOC_CAP"
    )
    # Calibrated minimum similarity (1 - cosine distance), keyed by model_key
    # (`model_id@dimension`). JSON object in the env var. A model with no entry
    # refuses to serve (P7-OD8). Values are set by the owner after the golden eval.
    retrieval_min_score_by_model: dict[str, float] = Field(
        default_factory=dict, validation_alias="AI_RETRIEVAL_MIN_SCORE_BY_MODEL"
    )

    @field_validator("internal_token")
    @classmethod
    def _validate_internal_token(cls, value: SecretStr) -> SecretStr:
        if len(value.get_secret_value().strip()) < 16:
            raise ValueError(
                "AI_INTERNAL_TOKEN must be at least 16 non-whitespace characters"
            )
        return value

    @field_validator("retrieval_min_score_by_model")
    @classmethod
    def _validate_calibrated_thresholds(
        cls, value: dict[str, float]
    ) -> dict[str, float]:
        for model_key, score in value.items():
            if not 0.0 <= score <= 1.0:
                raise ValueError(
                    f"calibrated threshold for {model_key} must be within [0, 1]"
                )
        return value


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance for the process."""
    return Settings()
```

### 7.2 `ai/src/modules/knowledge/retrieval.py` — full file

```python
"""Tenant-scoped retrieval and evidence shaping (Tasks 7.06, 7.07, 7.08).

The Retriever embeds the query, runs the tenant-scoped ANN search through the
repository (which sets app.org_id and filters by organisation), and returns
labelled Evidence. organisation_id and knowledge_base_ids come only from the
Django-signed execution context — never from the customer message (CLAUDE.md §6).

Each embedding model has a calibrated minimum similarity (P7-OD8). A model with
no calibrated threshold is refused before any embedding or database work, so a
mis-configured model fails closed rather than serving evidence filtered by a
wrong or default threshold.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from uuid import UUID

from src.modules.knowledge.embeddings.provider import EmbeddingProvider
from src.modules.knowledge.store.repository import ChunkRepository
from src.modules.knowledge.store.session import _sessionmaker


class RetrievalNotCalibratedError(Exception):
    """The active embedding model has no calibrated minimum similarity."""


@dataclass(frozen=True, slots=True)
class Evidence:
    label: str  # S1, S2, ... assigned after filtering
    chunk_id: int
    source_id: str
    content: str
    distance: float
    location: str
    title: str


class Retriever:
    def __init__(
        self,
        *,
        embedding_provider: EmbeddingProvider,
        top_k: int,
        overfetch: int,
        min_score_by_model: Mapping[str, float],
    ) -> None:
        self._embedder = embedding_provider
        self._top_k = top_k
        self._overfetch = overfetch
        self._min_scores: dict[str, float] = dict(min_score_by_model)

    async def retrieve(
        self,
        *,
        organisation_id: UUID,
        knowledge_base_ids: list[UUID],
        model_key: str,
        query: str,
    ) -> list[Evidence]:
        if not query.strip() or not knowledge_base_ids:
            return []
        min_score = self._min_scores.get(model_key)
        if min_score is None:
            raise RetrievalNotCalibratedError(
                f"no calibrated threshold for embedding model {model_key}"
            )
        embedded = await self._embedder.embed_text(query)
        async with _sessionmaker()() as session, session.begin():
            hits = await ChunkRepository(session).search(
                organisation_id=organisation_id,
                query_vector=embedded.vector,
                model_key=model_key,
                knowledge_base_ids=knowledge_base_ids,
                top_k=self._top_k,
                overfetch=self._overfetch,
            )
        evidence: list[Evidence] = []
        label_n = 1
        for hit in hits:
            # cosine distance in [0, 2]; similarity = 1 - distance.
            if (1.0 - hit.distance) < min_score:
                continue
            evidence.append(
                Evidence(
                    label=f"S{label_n}",
                    chunk_id=hit.chunk_id,
                    source_id=hit.source_id,
                    content=hit.content,
                    distance=hit.distance,
                    location=str(hit.citation.get("location", "")),
                    title=str(hit.citation.get("title", "")),
                )
            )
            label_n += 1
        return evidence


def format_sources_block(evidence: list[Evidence]) -> str:
    """Render evidence as delimited, labelled source blocks for the prompt.

    Each chunk is wrapped and its own `<` / `>` neutralised so content can never
    forge a closing tag or inject a new source (guide-11, CLAUDE.md §6).
    """
    blocks = []
    for item in evidence:
        safe = item.content.replace("<", "‹").replace(">", "›")
        blocks.append(f'<source id="{item.label}">\n{safe}\n</source>')
    return "\n".join(blocks)
```

### 7.3 `ai/src/main.py` — full file

```python
"""FastAPI application factory for the AI service (Tasks 6.01, 7.06/7.08).

No module-level ``app = create_app()``: uvicorn invokes
``--factory src.main:create_app`` so importing this module never triggers
Settings() or logging side effects.
"""

from __future__ import annotations

import logging

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.requests import Request

from src.infrastructure.config import Settings, get_settings
from src.infrastructure.internal_auth import InMemoryNonceStore, NonceStore
from src.infrastructure.logging import configure_logging
from src.infrastructure.middleware import CorrelationIdMiddleware
from src.infrastructure.redis_nonce_store import RedisNonceStore
from src.interfaces.api.v1.router import api_v1_router
from src.modules.common.exceptions import DomainError
from src.modules.health.routes import router as health_router
from src.modules.knowledge.embeddings.dependencies import get_embedding_provider
from src.modules.knowledge.retrieval import Retriever

logger = logging.getLogger("ai.app")


def _default_nonce_store(settings: Settings) -> NonceStore:
    if settings.knowledge_nonce_redis_url is None:
        return InMemoryNonceStore()  # dev and single-process tests
    return RedisNonceStore.from_url(
        settings.knowledge_nonce_redis_url.get_secret_value()
    )


def _build_retriever(settings: Settings) -> Retriever | None:
    if not settings.ai_knowledge_enabled:
        return None
    return Retriever(
        embedding_provider=get_embedding_provider(),
        top_k=settings.retrieval_top_k,
        overfetch=settings.retrieval_top_k * settings.retrieval_per_doc_cap,
        min_score_by_model=settings.retrieval_min_score_by_model,
    )


def create_app(
    settings: Settings | None = None,
    *,
    nonce_store: NonceStore | None = None,
) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.ai_debug)

    app = FastAPI(
        title="SharpPace AI Service",
        version="0.1.0",
        docs_url="/docs" if settings.ai_debug else None,
        redoc_url=None,
        openapi_url="/openapi.json" if settings.ai_debug else None,
    )
    app.state.settings = settings
    app.state.nonce_store = (
        nonce_store if nonce_store is not None else _default_nonce_store(settings)
    )
    app.state.retriever = _build_retriever(settings)
    app.add_middleware(CorrelationIdMiddleware)

    @app.exception_handler(DomainError)
    async def _domain_error_handler(_: Request, exc: DomainError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.message, "code": exc.code},
        )

    @app.exception_handler(RequestValidationError)
    async def _validation_error_handler(
        _: Request, _exc: RequestValidationError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={"detail": "Invalid request payload.", "code": "validation_error"},
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http_error_handler(
        _: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": str(exc.detail), "code": "http_error"},
        )

    @app.exception_handler(Exception)
    async def _unhandled_error_handler(_: Request, exc: Exception) -> JSONResponse:
        logger.exception("unhandled_exception", exc_info=exc)
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error.", "code": "internal_error"},
        )

    app.include_router(health_router)
    app.include_router(api_v1_router)
    return app
```

### 7.4 Test files to update at incorporation

These are test files, which I may edit directly. They are listed here so the change is reviewed with the code. They are **not** changed yet, because they currently pass against the existing `min_score` API and changing them now would break them before the implementation lands.

#### 7.4.1 `ai/tests/unit/test_retrieval.py` — full file

```python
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
```

#### 7.4.2 `ai/tests/integration/test_retrieval_quality.py` — replace `_golden_retriever` only

```python
async def _golden_retriever(db_engine, provider, monkeypatch, *, min_score=0.2):
    maker = async_sessionmaker(db_engine, expire_on_commit=False, class_=AsyncSession)
    monkeypatch.setattr(retrieval_mod, "_sessionmaker", lambda: maker)
    return Retriever(
        embedding_provider=provider,
        top_k=6,
        overfetch=8,
        min_score_by_model={provider.model_key: min_score},
    )
```

#### 7.4.3 `ai/tests/integration/test_retrieval_eval_real.py` — replace the `Retriever(...)` construction and the module docstring reference

Replace the `retriever = Retriever(...)` statement with:

```python
    retriever = Retriever(
        embedding_provider=provider,
        top_k=6,
        overfetch=8,
        min_score_by_model={model_key: 0.0},
    )
```

`min_score_by_model={model_key: 0.0}` is deliberate: the nightly eval measures recall, not the production threshold, so it must not filter hits. The production value is the owner's calibration.

## 8. Test mapping

| Requirement | Test | File | Status |
|---|---|---|---|
| Settings map defaults to empty | `test_calibration_map_defaults_to_empty` | `tests/unit/test_retrieval_calibration.py` | RED until incorporated |
| Map loads from `AI_RETRIEVAL_MIN_SCORE_BY_MODEL` JSON | `test_calibration_map_loads_from_env_json` | same | RED |
| Values outside [0, 1] rejected | `test_calibration_value_outside_unit_interval_is_rejected[-0.1, 1.5]` | same | RED |
| Uncalibrated model refuses before any DB or search | `test_uncalibrated_model_refuses_before_any_work` | same | RED |
| Empty map refuses every serving request | `test_empty_calibration_map_refuses_every_serving_request` | same | RED |
| Calibrated threshold for active model filters hits | `test_calibrated_threshold_for_active_model_filters_hits` | same | RED |
| Threshold is per model, not global | `test_threshold_is_per_model_not_global` | same | RED |
| Retrieval uses signed-context org, ignores message | `test_uses_signed_context_org` | `tests/unit/test_retrieval.py` | Updated in 7.4.1 |
| Surviving hits labelled S1, S2 in order | `test_surviving_hits_are_labelled_in_order` | same | Updated in 7.4.1 |
| Golden set recall@1 with calibrated threshold | `test_golden_set_recall_at_1_is_perfect` | `tests/integration/test_retrieval_quality.py` | Updated in 7.4.2 |
| Retrieval error escalates, never answers | `test_retrieval_error_escalates` | `tests/unit/test_graph.py` | Already passing, no change |

Current state before incorporation: the 8 calibration tests are RED, and everything else still passes against the existing `min_score` API.

## 9. Verification plan (after incorporation)

1. `python -m pytest tests/unit/test_retrieval_calibration.py -q` → 8 passed.
2. `python -m pytest tests/unit/test_retrieval.py -q` → passed, with 7.4.1 applied.
3. `python -m pytest tests/integration/test_retrieval_quality.py -q` → passed, with 7.4.2 applied. The HNSW gate stays opt-in.
4. Full suite: `python -m pytest --cov=src -q`. Expect 301 passed (293 now, plus 8 calibration tests), 2 skipped (the opt-in gates).
5. `python -m ruff check .` and `python -m ruff format --check .` from `ai/`.

## 10. Owner decisions needed

1. Approve this proposal, or request changes.
2. Confirm removing the old `retrieval_min_score` field (section 6 upgrade note) rather than keeping it as a deprecated fallback. Removing it is the recommendation, since keeping it would leave two sources of truth.

AWAITING PROJECT-OWNER APPROVAL — DO NOT IMPLEMENT DIRECTLY IN IDE.
