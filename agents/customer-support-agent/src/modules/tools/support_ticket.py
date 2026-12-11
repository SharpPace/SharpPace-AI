"""``create_support_ticket``: a bounded internal write (Task 8.08).

Risk tier ``internal_write``: it may only create a support record for the signed
organisation and conversation, at most one open ticket per conversation, with a
single attempt. It never refunds, cancels, charges or changes an account.

The ticket store is a ``TicketSink`` adapter. The Django ``support`` app (Phase 9)
will supply the real one, so none is registered in production yet and the tool is
not offered to the model until then. A real sink must make
``create_if_none_open`` atomic and write an audit event that holds ids, category
and priority only, never the summary text.
"""

from __future__ import annotations

import re
import unicodedata
import uuid
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.modules.execution_context.schemas import ExecutionContext
from src.modules.tools.exceptions import TenantMismatchError, ToolValidationError
from src.modules.tools.schemas import RISK_INTERNAL_WRITE, ToolSpec
from src.modules.tools.validator import ensure_same_tenant

TICKET_TOOL_NAME = "create_support_ticket"
TICKET_CAPABILITY = "tools.create_support_ticket"
MAX_SUMMARY_CHARACTERS = 500
_TICKET_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")

Category = Literal["order", "product", "delivery", "returns", "billing", "other"]
# No "urgent": the model must not be able to self-escalate priority.
Priority = Literal["low", "normal", "high"]


class TicketRef(BaseModel):
    """What a TicketSink returns."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    ticket_id: str
    organisation_id: uuid.UUID
    conversation_id: uuid.UUID
    status: str


class TicketSink(Protocol):
    async def create_if_none_open(
        self,
        *,
        organisation_id: uuid.UUID,
        conversation_id: uuid.UUID,
        category: str,
        priority: str,
        summary: str,
        correlation_id: str,
    ) -> tuple[TicketRef, bool]:
        """Return (ticket, created). If the conversation already has an open
        ticket, return that one with ``created=False``."""
        ...


def _one_clean_line(value: str) -> str:
    chars: list[str] = []
    for ch in value:
        if ch in "\r\n\t":
            chars.append(" ")
        elif unicodedata.category(ch) not in {"Cc", "Cf"}:
            chars.append(ch)
    return " ".join("".join(chars).split())


class TicketRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: Category
    priority: Priority = "normal"
    summary: str = Field(max_length=MAX_SUMMARY_CHARACTERS)

    @field_validator("summary", mode="after")
    @classmethod
    def _clean(cls, value: str) -> str:
        cleaned = _one_clean_line(value)
        if not cleaned:
            raise ValueError("summary must not be empty")
        return cleaned


class TicketOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ticket_id: str
    created: bool
    status: Literal["open"]
    # Fixed: the model may not claim a human has acted until the platform says so.
    human_review: Literal["pending"] = "pending"


class CreateSupportTicketTool:
    spec = ToolSpec(
        name=TICKET_TOOL_NAME,
        description=(
            "Log a support ticket so a human colleague can follow up. Use it when "
            "the customer needs help you cannot give. A conversation has at most "
            "one open ticket. This does not resolve anything: tell the customer a "
            "ticket was logged and a human has not yet reviewed it."
        ),
        input_model=TicketRequest,
        output_model=TicketOutput,
        required_capability=TICKET_CAPABILITY,
        risk=RISK_INTERNAL_WRITE,
        timeout_seconds=5.0,
        max_attempts=1,
    )

    def __init__(self, sink: TicketSink) -> None:
        self._sink = sink

    async def run(
        self, context: ExecutionContext, arguments: TicketRequest
    ) -> TicketOutput:
        conversation_id = context.conversation_id
        if conversation_id is None:
            raise ToolValidationError("invalid_context")
        # Scope comes from the signed context only, never from the arguments.
        ref, created = await self._sink.create_if_none_open(
            organisation_id=context.organisation_id,
            conversation_id=conversation_id,
            category=arguments.category,
            priority=arguments.priority,
            summary=arguments.summary,
            correlation_id=context.correlation_id,
        )
        ensure_same_tenant(context, ref.organisation_id)
        if ref.conversation_id != conversation_id:
            raise TenantMismatchError
        if not _TICKET_ID.match(ref.ticket_id) or ref.status != "open":
            raise ToolValidationError("invalid_output")
        return TicketOutput(ticket_id=ref.ticket_id, created=created, status="open")
