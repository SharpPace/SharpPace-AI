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

    @field_validator("internal_token")
    @classmethod
    def _validate_internal_token(cls, value: SecretStr) -> SecretStr:
        if len(value.get_secret_value().strip()) < 16:
            raise ValueError(
                "AI_INTERNAL_TOKEN must be at least 16 non-whitespace characters"
            )
        return value


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance for the process."""
    return Settings()
