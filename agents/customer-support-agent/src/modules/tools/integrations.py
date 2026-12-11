"""Per-call integration lookup for the tool validator (Task 8.09).

The agent asks Django, over a signed internal route, whether the organisation has a
connected integration. Only the connection id, type, status and non-secret config come
back; credentials never leave Django. Every failure becomes ``IntegrationLookupError``
with a fixed message, and callers fail closed.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Callable
from typing import Any, Literal, Protocol

from pydantic import BaseModel, ConfigDict, ValidationError

from src.modules.knowledge.ingestion.django_client import DjangoInternalClient
from src.modules.knowledge.ingestion.errors import IngestionError
from src.modules.tools.exceptions import IntegrationLookupError

_TYPE_RE = re.compile(r"^[a-z][a-z0-9_]{1,39}$")
_FAILED = "integration lookup failed"


class IntegrationBinding(BaseModel):
    """Django's answer. ``available`` is true only for a connected integration."""

    model_config = ConfigDict(frozen=True)

    organisation_id: uuid.UUID
    integration_type: str
    available: bool
    status: Literal["none", "pending", "connected", "error", "disconnected"]
    connection_id: uuid.UUID | None = None
    config: dict[str, Any] = {}
    credential_version: int | None = None


class IntegrationResolver(Protocol):
    async def resolve(
        self, organisation_id: uuid.UUID, integration_type: str
    ) -> IntegrationBinding: ...


class DjangoIntegrationResolver:
    """Signed Django lookup. A fresh client per call keeps the lifecycle simple."""

    def __init__(
        self, client_factory: Callable[[], DjangoInternalClient] | None = None
    ) -> None:
        self._client_factory = client_factory

    async def resolve(
        self, organisation_id: uuid.UUID, integration_type: str
    ) -> IntegrationBinding:
        if not _TYPE_RE.fullmatch(integration_type):
            raise IntegrationLookupError(_FAILED)
        factory = self._client_factory or DjangoInternalClient.from_settings
        try:
            async with factory() as client:
                data = await client.get_integration_binding(
                    str(organisation_id), integration_type
                )
            return IntegrationBinding.model_validate(data)
        except (IngestionError, ValidationError):
            raise IntegrationLookupError(_FAILED) from None
