"""Production composition of the agent's tools (Task 8.12).

One place decides which tools exist. A tool is registered only when the source it
needs is configured, so a deployment without a commerce platform or ticket store
offers the model nothing. Nothing is configured by default: the first platform
(open decision) and the Phase 9 ``support`` app supply the real sources.
"""

from __future__ import annotations

from dataclasses import dataclass

from src.modules.agent_runtime.descriptor import DECLARED_CAPABILITIES
from src.modules.tools.approval import ApprovalSink
from src.modules.tools.gateway import ToolGateway
from src.modules.tools.integrations import IntegrationResolver
from src.modules.tools.order_status import (
    GetOrderStatusTool,
    OrderSource,
    VerificationLimiter,
)
from src.modules.tools.product_information import (
    GetProductInformationTool,
    ProductSource,
)
from src.modules.tools.registry import ToolRegistry
from src.modules.tools.support_ticket import CreateSupportTicketTool, TicketSink
from src.modules.tools.validator import ToolValidator


@dataclass(frozen=True)
class ToolSources:
    product: ProductSource | None = None
    order: OrderSource | None = None
    ticket: TicketSink | None = None
    approval: ApprovalSink | None = None


def build_tooling(
    sources: ToolSources, resolver: IntegrationResolver
) -> tuple[ToolRegistry, ToolGateway]:
    registry = ToolRegistry(declared_capabilities=DECLARED_CAPABILITIES)
    if sources.product is not None:
        registry.register(GetProductInformationTool(sources.product))
    if sources.order is not None:
        # One limiter per app, so lockouts persist across requests.
        registry.register(
            GetOrderStatusTool(sources.order, limiter=VerificationLimiter())
        )
    if sources.ticket is not None:
        registry.register(CreateSupportTicketTool(sources.ticket))
    gateway = ToolGateway(registry, validator=ToolValidator(resolver))
    return registry, gateway
