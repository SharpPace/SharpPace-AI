"""Agent descriptor (agent -> planner) and catalogue (planner -> Django) schemas."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from agent_contracts.v1.types import (
    CONTRACT_VERSION,
    AgentId,
    Capability,
    ContractVersion,
    SafeCode,
)

AGENT_INVOKE_PATH = "/api/v1/agent/invoke"
AGENT_DESCRIPTOR_PATH = "/api/v1/agent/descriptor"
SUPPORTED_CONTRACT_VERSIONS: frozenset[str] = frozenset({CONTRACT_VERSION})

MAX_DECLARED_CAPABILITIES = 64
MAX_CATALOGUE_AGENTS = 20

VersionString = Annotated[str, StringConstraints(pattern=r"^\d+\.\d+$")]
CatalogueState = Literal["healthy", "degraded", "unhealthy", "disabled", "unknown"]


class AgentDescriptor(BaseModel):
    """What an agent says about itself. Carries no endpoints, prompts or secrets.

    ``contract_version`` is any ``major.minor`` string, not only ``1.0``: a descriptor
    is how a version mismatch is discovered, so the planner must be able to parse one
    that speaks a version it does not support and report it as unsupported.
    """

    model_config = ConfigDict(extra="forbid")

    contract_version: VersionString
    agent_id: AgentId
    supported_contract_versions: list[VersionString] = Field(min_length=1, max_length=5)
    declared_capabilities: list[Capability] = Field(
        max_length=MAX_DECLARED_CAPABILITIES
    )

    @model_validator(mode="after")
    def _supports_own_version(self) -> AgentDescriptor:
        if self.contract_version not in self.supported_contract_versions:
            raise ValueError("descriptor must support the contract version it speaks")
        return self


class CatalogueEntry(BaseModel):
    """One deployed agent as the planner reports it. Never includes the base URL."""

    model_config = ConfigDict(extra="forbid")

    agent_id: AgentId
    enabled: bool
    state: CatalogueState
    contract_version: ContractVersion
    declared_capabilities: list[Capability] = Field(
        max_length=MAX_DECLARED_CAPABILITIES
    )
    effective_capabilities: list[Capability] = Field(
        max_length=MAX_DECLARED_CAPABILITIES
    )
    last_checked_epoch_ms: int | None = None
    last_error_code: SafeCode | None = None

    @model_validator(mode="after")
    def _consistent(self) -> CatalogueEntry:
        if self.enabled != (self.state != "disabled"):
            raise ValueError("enabled and state must agree")
        if not set(self.effective_capabilities) <= set(self.declared_capabilities):
            raise ValueError("effective capabilities must be a subset of declared")
        return self


class CatalogueResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    contract_version: ContractVersion
    agents: list[CatalogueEntry] = Field(max_length=MAX_CATALOGUE_AGENTS)

    @model_validator(mode="after")
    def _unique_ids(self) -> CatalogueResponse:
        ids = [a.agent_id for a in self.agents]
        if len(ids) != len(set(ids)):
            raise ValueError("agent ids must be unique")
        return self
