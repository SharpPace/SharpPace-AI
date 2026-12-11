"""Typed settings for the AI service, read from AI_* environment variables."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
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
    ai_db_pool_size: int = Field(
        default=5, ge=1, le=50, validation_alias="AI_DB_POOL_SIZE"
    )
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
        default="amazon.titan-embed-text-v2:0@1024",
        validation_alias="AI_EMBEDDING_MODEL_KEY",
    )
    # int, not Literal: env values arrive as strings and pydantic does not coerce
    # a string to an int-valued Literal. The allowed set is checked below.
    embedding_dimension: int = Field(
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
        default=25 * 1024 * 1024,
        ge=1024,
        validation_alias="AI_INGEST_MAX_DOCUMENT_BYTES",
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
        default=2_000_000,
        ge=0,
        validation_alias="AI_EMBED_TOKEN_BUDGET_PER_ORG_PER_DAY",
    )

    # Retrieval.
    retrieval_top_k: int = Field(
        default=6, ge=1, le=50, validation_alias="AI_RETRIEVAL_TOP_K"
    )
    retrieval_per_doc_cap: int = Field(
        default=2, ge=1, le=10, validation_alias="AI_RETRIEVAL_PER_DOC_CAP"
    )
    # Calibrated minimum similarity (1 - cosine distance), keyed by model_key
    # (`model_id@dimension`). JSON object in the env var. A model with no entry
    # refuses to serve (P7-OD8). Values are set by the owner after the golden eval.
    retrieval_min_score_by_model: dict[str, float] = Field(
        default_factory=dict, validation_alias="AI_RETRIEVAL_MIN_SCORE_BY_MODEL"
    )

    # Hop 2 (planner -> this agent): ``{key_id: secret}``, JSON in the env var. At most
    # two active keys so one can be rotated without downtime. Optional so deployments
    # that do not use the planner still boot; the hop-2 routes then refuse everything.
    planner_to_agent_keys: dict[str, SecretStr] | None = Field(
        default=None, validation_alias="AI_PLANNER_TO_AGENT_KEYS"
    )

    @field_validator("planner_to_agent_keys")
    @classmethod
    def _validate_hop2_keys(
        cls, keys: dict[str, SecretStr] | None
    ) -> dict[str, SecretStr] | None:
        if keys is None:
            return None
        if not 1 <= len(keys) <= 2:
            raise ValueError("1 to 2 active hop-2 keys are required")
        for key_id, secret in keys.items():
            if not key_id or len(key_id) > 64:
                raise ValueError("hop-2 key ids must be 1-64 characters")
            if len(secret.get_secret_value().encode()) < 32:
                raise ValueError("hop-2 keys must be at least 32 bytes")
        return keys

    @model_validator(mode="after")
    def _hops_use_different_secrets(self) -> Settings:
        if self.planner_to_agent_keys is not None:
            hop2 = {s.get_secret_value() for s in self.planner_to_agent_keys.values()}
            if self.internal_token.get_secret_value() in hop2:
                raise ValueError("each hop must use different secrets")
        return self

    def hop2_secrets(self) -> dict[str, str]:
        """Plain-string keys for the signature verifier. Empty when unconfigured."""
        return {
            key_id: secret.get_secret_value()
            for key_id, secret in (self.planner_to_agent_keys or {}).items()
        }

    @field_validator("internal_token")
    @classmethod
    def _validate_internal_token(cls, value: SecretStr) -> SecretStr:
        if len(value.get_secret_value().strip()) < 16:
            raise ValueError(
                "AI_INTERNAL_TOKEN must be at least 16 non-whitespace characters"
            )
        return value

    @field_validator("embedding_dimension")
    @classmethod
    def _validate_embedding_dimension(cls, value: int) -> int:
        if value not in (1024, 512, 256):
            raise ValueError("AI_EMBEDDING_DIMENSION must be 1024, 512 or 256")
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
