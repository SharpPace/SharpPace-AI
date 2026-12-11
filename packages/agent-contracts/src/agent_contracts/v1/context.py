"""Trusted execution context carried from Django through the planner to an agent."""

from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from agent_contracts.v1.types import Capability


class AgentConfig(BaseModel):
    """The agent's published configuration, loaded and signed by Django."""

    model_config = ConfigDict(extra="forbid")

    instructions: str = Field(min_length=1, max_length=16_000)
    escalation_enabled: bool = Field(default=True, strict=True)
    max_response_characters: int = Field(default=2000, gt=0, le=20_000, strict=True)


class ExecutionContext(BaseModel):
    """Identity, tenant and permission facts. Originates in Django only."""

    model_config = ConfigDict(extra="forbid")

    organisation_id: UUID
    user_id: UUID | None = None
    agent_version: int | None = Field(default=None, ge=1, strict=True)
    conversation_id: UUID | None = None
    allowed_capabilities: list[Capability] = Field(default_factory=list, max_length=64)
    knowledge_base_ids: list[UUID] = Field(default_factory=list, max_length=20)
    embedding_model_key: str = Field(default="", max_length=100)
    agent_config: AgentConfig
