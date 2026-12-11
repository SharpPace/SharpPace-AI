"""Independent tool permission, tenant and integration validator (Task 8.09).

The gateway decides first; this validator re-checks on its own, so a bug in one
layer does not open the other. It never trusts the model, the arguments or a
lookup answer that names another tenant. Handlers use ``ensure_same_tenant`` on
anything a provider returns. Messages carry no ids.
"""

from __future__ import annotations

import uuid
from typing import Any

from src.modules.execution_context.schemas import ExecutionContext
from src.modules.tools.exceptions import (
    IntegrationLookupError,
    TenantMismatchError,
    ToolValidationError,
)
from src.modules.tools.integrations import IntegrationBinding, IntegrationResolver
from src.modules.tools.schemas import (
    RISK_DESTRUCTIVE,
    RISK_INTERNAL_WRITE,
    RISK_WRITE,
    ToolSpec,
)

_NIL_UUID = uuid.UUID(int=0)


def ensure_same_tenant(
    context: ExecutionContext, resource_organisation_id: Any
) -> None:
    """Raise ``TenantMismatchError`` unless the resource is the caller's own."""
    try:
        other = uuid.UUID(str(resource_organisation_id))
    except ValueError:
        raise TenantMismatchError from None
    if other != context.organisation_id:
        raise TenantMismatchError


class ToolValidator:
    def __init__(self, resolver: IntegrationResolver) -> None:
        self._resolver = resolver

    async def validate(self, spec: ToolSpec, context: Any) -> IntegrationBinding | None:
        """Return the integration binding for tools that need one, else None."""
        if (
            not isinstance(context, ExecutionContext)
            or context.organisation_id == _NIL_UUID
        ):
            raise ToolValidationError("invalid_context")
        if spec.risk == RISK_DESTRUCTIVE:
            raise ToolValidationError("unsafe_operation")
        if spec.required_capability not in context.allowed_capabilities:
            raise ToolValidationError("permission_denied")
        if spec.risk == RISK_WRITE:
            raise ToolValidationError("approval_required")
        if spec.risk == RISK_INTERNAL_WRITE and context.conversation_id is None:
            raise ToolValidationError("permission_denied")
        if spec.integration_type is None:
            return None
        return await self._integration(spec.integration_type, context)

    async def _integration(
        self, integration_type: str, context: ExecutionContext
    ) -> IntegrationBinding:
        try:
            binding = await self._resolver.resolve(
                context.organisation_id, integration_type
            )
        except IntegrationLookupError:
            raise ToolValidationError("provider_error") from None
        if binding.organisation_id != context.organisation_id:
            raise TenantMismatchError
        if (
            binding.integration_type != integration_type
            or not binding.available
            or binding.status != "connected"
            or binding.connection_id is None
        ):
            raise ToolValidationError("integration_unavailable")
        return binding
