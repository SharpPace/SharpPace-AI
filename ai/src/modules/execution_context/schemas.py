"""Validated execution context and execute request schemas (Tasks 6.03, 7.06)."""

from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class AgentConfig(BaseModel):
    """The agent's published configuration, loaded and signed by Django."""

    model_config = ConfigDict(extra="forbid")

    instructions: str = Field(min_length=1, max_length=16_000)
    escalation_enabled: bool = Field(default=True, strict=True)
    max_response_characters: int = Field(default=2000, gt=0, le=20_000, strict=True)
    # Phase 7: which knowledge bases this agent may read, and the embedding model
    # key its chunks were written under. Both come from Django, signed.
    knowledge_base_ids: list[UUID] = Field(default_factory=list)
    embedding_model_key: str = Field(default="", max_length=100)


class PermissionContext(BaseModel):
    """Typed capability projection from Django (Phase 3)."""

    model_config = ConfigDict(extra="forbid")

    membership_id: UUID | None = None
    permissions: list[str] = Field(default_factory=list)
    authorization_version: int | None = None


class ExecutionContext(BaseModel):
    """Validated, trusted context for one agent execution."""

    model_config = ConfigDict(extra="forbid")

    organisation_id: UUID
    user_id: UUID | None = None
    agent_id: UUID
    agent_version: int | None = Field(default=None, ge=1, strict=True)
    conversation_id: UUID | None = None
    allowed_capabilities: list[str] = Field(default_factory=list)
    permission_context: PermissionContext = Field(default_factory=PermissionContext)
    correlation_id: str = Field(min_length=1, max_length=128)
    agent_config: AgentConfig


class ExecuteInput(BaseModel):
    """Untrusted customer input, strictly bounded."""

    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=1, max_length=10_000)

    @field_validator("message")
    @classmethod
    def _non_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("input.message must not be blank")
        return value


class ExecuteRequest(BaseModel):
    """Top-level signed request body for POST /api/v1/agent/execute."""

    model_config = ConfigDict(extra="forbid")

    context: ExecutionContext
    input: ExecuteInput
