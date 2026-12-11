"""What this agent declares about itself (served at the descriptor path)."""

from __future__ import annotations

from agent_contracts.v1 import (
    CONTRACT_VERSION,
    SUPPORTED_CONTRACT_VERSIONS,
    AgentDescriptor,
)

AGENT_ID = "customer-support-agent"
# Exactly what the planner's catalogue lists for this agent. The planner narrows by
# intersection, so declaring more here could never widen what it is granted.
DECLARED_CAPABILITIES = (
    "knowledge.view",
    "tools.create_support_ticket",
    "tools.get_order_status",
    "tools.get_product_information",
)
EXECUTE_CAPABILITY = "agents.execute"


def build_descriptor() -> AgentDescriptor:
    return AgentDescriptor(
        contract_version=CONTRACT_VERSION,
        agent_id=AGENT_ID,
        supported_contract_versions=sorted(SUPPORTED_CONTRACT_VERSIONS),
        declared_capabilities=list(DECLARED_CAPABILITIES),
    )
