"""Typed settings for the platform planner, read from PLANNER_* environment variables.

The planner is stateless: there is deliberately no database setting. Keys are
``{key_id: secret}`` maps (JSON in the environment); at most two are active per hop so a
key can be rotated without downtime. Each hop must use different secrets.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal, Self

from agent_contracts.v1.types import AgentId, Capability, ContractVersion
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    field_validator,
    model_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict

MIN_KEY_BYTES = 32
MAX_ACTIVE_KEYS = 2


def _validate_keys(keys: dict[str, SecretStr]) -> dict[str, SecretStr]:
    if not 1 <= len(keys) <= MAX_ACTIVE_KEYS:
        raise ValueError(f"1 to {MAX_ACTIVE_KEYS} active keys are required")
    for key_id, secret in keys.items():
        if not key_id or len(key_id) > 64:
            raise ValueError("key ids must be 1-64 characters")
        if len(secret.get_secret_value().encode()) < MIN_KEY_BYTES:
            raise ValueError(f"keys must be at least {MIN_KEY_BYTES} bytes")
    return keys


class AdditionalAgentSettings(BaseModel):
    """An extra specialist agent. Holds no credentials (hop-2 keys are shared)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    agent_id: AgentId
    base_url: str
    enabled: bool = True
    declared_capabilities: list[Capability] = Field(max_length=64)
    contract_version: ContractVersion = "1.0"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="PLANNER_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    planner_debug: bool = False
    planner_environment: Literal["dev", "prod"] = "dev"

    # Hop 1 (Django to planner) and hop 2 (planner to agent) use separate secrets.
    django_to_planner_keys: dict[str, SecretStr]
    planner_to_agent_keys: dict[str, SecretStr]
    planner_to_agent_signing_key_id: str | None = None

    context_max_age_seconds: int = Field(default=30, ge=1, le=300)
    context_max_future_skew_seconds: int = Field(default=5, ge=0, le=60)
    max_request_body_bytes: int = Field(default=131_072, ge=1024, le=1_048_576)
    max_agent_response_bytes: int = Field(default=262_144, ge=1024, le=2_097_152)
    nonce_redis_url: SecretStr | None = None

    # Specialist agent catalogue (Task 8.03 replaces this with a fuller registry).
    customer_support_agent_url: str
    customer_support_agent_enabled: bool = True
    additional_agents: list[AdditionalAgentSettings] = Field(
        default_factory=list, max_length=9
    )

    # Circuit breaker fed by delegation outcomes.
    agent_failure_threshold: int = Field(default=3, ge=1, le=10)
    agent_cooldown_seconds: int = Field(default=30, ge=1, le=600)

    # Execution budget given to each delegated call. Bounded by the contract limits.
    max_delegation_depth: int = Field(default=1, ge=0, le=3)
    agent_llm_calls: int = Field(default=3, ge=0, le=50)
    agent_tool_calls: int = Field(default=4, ge=0, le=20)
    agent_tool_rounds: int = Field(default=2, ge=0, le=5)
    agent_deadline_seconds: float = Field(default=15.0, ge=1.0, le=60.0)

    @field_validator("django_to_planner_keys", "planner_to_agent_keys")
    @classmethod
    def _keys(cls, keys: dict[str, SecretStr]) -> dict[str, SecretStr]:
        return _validate_keys(keys)

    @field_validator("customer_support_agent_url")
    @classmethod
    def _url(cls, value: str) -> str:
        if not value.startswith(("http://", "https://")):
            raise ValueError("agent URL must be http or https")
        return value.rstrip("/")

    @model_validator(mode="after")
    def _production_uses_https(self) -> Self:
        if self.planner_environment == "prod":
            urls = [self.customer_support_agent_url]
            urls += [a.base_url for a in self.additional_agents]
            if any(not u.startswith("https://") for u in urls):
                raise ValueError("agent URLs must be https in production")
        return self

    @model_validator(mode="after")
    def _hops_use_different_secrets(self) -> Self:
        hop1 = {s.get_secret_value() for s in self.django_to_planner_keys.values()}
        hop2 = {s.get_secret_value() for s in self.planner_to_agent_keys.values()}
        if hop1 & hop2:
            raise ValueError("each hop must use different secrets")
        return self

    def hop1_secrets(self) -> dict[str, str]:
        return {k: v.get_secret_value() for k, v in self.django_to_planner_keys.items()}

    def hop2_secrets(self) -> dict[str, str]:
        return {k: v.get_secret_value() for k, v in self.planner_to_agent_keys.items()}


@lru_cache
def get_settings() -> Settings:
    return Settings()
