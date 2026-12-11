"""Human approval request types (Task 8.10).

A model that proposes a ``write`` or ``destructive`` tool never gets it run: the
turn ends as an escalation and a pending approval request is handed to an
``ApprovalSink``. The request holds safe metadata only (tool name, risk, reason,
identifiers, a hash of the arguments), never the arguments themselves.

The Django ``support``/escalation app (Phase 9) will supply the real sink, so none
is configured yet. Escalation does not depend on the sink: a missing or failing
sink never loses the handoff.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from typing import Any, Literal, Protocol

from pydantic import BaseModel, ConfigDict

ApprovalReason = Literal["approval_required", "unsafe_operation"]
APPROVAL_CATEGORIES = frozenset({"approval_required", "unsafe_operation"})

# Fixed customer-facing text: it never claims the action happened or that a human
# has already acted (the platform has to confirm that).
APPROVAL_CUSTOMER_MESSAGE = (
    "I can't do that myself, so I've passed your request to a human colleague. "
    "It has not been reviewed yet, and nothing has been changed on your account "
    "or order."
)


class ApprovalRequest(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    tool_name: str
    risk: str
    reason: ApprovalReason
    organisation_id: uuid.UUID
    conversation_id: uuid.UUID | None
    correlation_id: str
    call_id: str
    args_sha256: str


class ApprovalReceipt(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    request_id: str
    organisation_id: uuid.UUID
    status: Literal["pending"]


class ApprovalSink(Protocol):
    async def submit(self, request: ApprovalRequest) -> ApprovalReceipt: ...


def args_digest(arguments: dict[str, Any]) -> str:
    """A stable hash of the arguments, so a reviewer can match a request to a call
    without the arguments being stored."""
    canonical = json.dumps(arguments, sort_keys=True, default=str, ensure_ascii=True)
    return hashlib.sha256(canonical.encode()).hexdigest()
