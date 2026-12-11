"""Read-only ``get_order_status`` tool with server-side verification (Task 8.07).

The customer proves they own an order with two factors: the order number plus
either the order email or the delivery postcode. The model only relays what the
customer typed. The comparison happens here, against the platform record, and the
verification factors are never returned.

Platform-neutral like ``get_product_information``: an ``OrderSource`` adapter does
the lookup and none is registered in production until a platform is chosen.
"""

from __future__ import annotations

import datetime
import hmac
import re
import time
import uuid
from collections import OrderedDict
from collections.abc import Callable
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from src.modules.execution_context.schemas import ExecutionContext
from src.modules.tools.exceptions import ToolValidationError
from src.modules.tools.integrations import IntegrationBinding
from src.modules.tools.product_information import INTEGRATION_TYPE
from src.modules.tools.schemas import ToolSpec
from src.modules.tools.validator import ensure_same_tenant

ORDER_TOOL_NAME = "get_order_status"
ORDER_CAPABILITY = "tools.get_order_status"
MAX_VERIFICATION_FAILURES = 3
_STATUSES = (
    "pending",
    "processing",
    "shipped",
    "delivered",
    "cancelled",
    "refunded",
    "unknown",
)
_ORDER_NUMBER = re.compile(r"^[A-Za-z0-9#_-]{1,40}$")
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_POSTCODE = re.compile(r"^[A-Za-z0-9 ]{2,12}$")


class OrderRecord(BaseModel):
    """What an OrderSource returns. It holds the factors so the tool can verify
    them, and the owning organisation so the tool can refuse foreign records."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    organisation_id: uuid.UUID
    order_number: str
    customer_email: str
    postcode: str
    status: str
    placed_on: datetime.date | None = None
    shipped_on: datetime.date | None = None
    carrier: str | None = None
    tracking_number: str | None = None
    estimated_delivery: datetime.date | None = None
    item_count: int = 0


class OrderSource(Protocol):
    async def lookup(
        self, *, binding: IntegrationBinding, order_number: str
    ) -> OrderRecord | None: ...


class OrderLookup(BaseModel):
    model_config = ConfigDict(extra="forbid")

    order_number: str = Field(max_length=40)
    email: str | None = Field(default=None, max_length=254)
    postcode: str | None = Field(default=None, max_length=12)

    @field_validator("order_number", "email", "postcode", mode="before")
    @classmethod
    def _strip(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @model_validator(mode="after")
    def _one_factor(self) -> OrderLookup:
        if not _ORDER_NUMBER.match(self.order_number):
            raise ValueError("order_number is not valid")
        if (self.email is None) == (self.postcode is None):
            raise ValueError("provide exactly one of email or postcode")
        if self.email is not None and not _EMAIL.match(self.email):
            raise ValueError("email is not valid")
        if self.postcode is not None and not _POSTCODE.match(self.postcode):
            raise ValueError("postcode is not valid")
        return self


class OrderSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    order_number: str
    status: Literal[
        "pending",
        "processing",
        "shipped",
        "delivered",
        "cancelled",
        "refunded",
        "unknown",
    ]
    placed_on: datetime.date | None
    shipped_on: datetime.date | None
    carrier: str | None
    tracking_number: str | None
    estimated_delivery: datetime.date | None
    item_count: int = Field(ge=0)


class OrderStatusOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    found: bool
    order: OrderSummary | None


class VerificationLimiter:
    """Bounds wrong guesses per organisation and conversation.

    In-process and bounded; with several workers each keeps its own count, so a
    shared (Redis) limiter is a recommended hardening step before real traffic.
    """

    def __init__(
        self,
        *,
        window_seconds: float = 900.0,
        capacity: int = 1024,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._window = window_seconds
        self._capacity = max(capacity, 1)
        self._clock = clock
        self._failures: OrderedDict[tuple[uuid.UUID, uuid.UUID], list[float]] = (
            OrderedDict()
        )

    def _recent(self, key: tuple[uuid.UUID, uuid.UUID]) -> list[float]:
        cutoff = self._clock() - self._window
        recent = [t for t in self._failures.get(key, []) if t > cutoff]
        if recent:
            self._failures[key] = recent
        else:
            self._failures.pop(key, None)
        return recent

    def is_locked(self, organisation_id: uuid.UUID, conversation_id: uuid.UUID) -> bool:
        return len(self._recent((organisation_id, conversation_id))) >= (
            MAX_VERIFICATION_FAILURES
        )

    def record_failure(
        self, organisation_id: uuid.UUID, conversation_id: uuid.UUID
    ) -> None:
        key = (organisation_id, conversation_id)
        recent = self._recent(key)
        recent.append(self._clock())
        self._failures[key] = recent
        self._failures.move_to_end(key)
        while len(self._failures) > self._capacity:
            self._failures.popitem(last=False)

    def clear(self, organisation_id: uuid.UUID, conversation_id: uuid.UUID) -> None:
        self._failures.pop((organisation_id, conversation_id), None)

    def size(self) -> int:
        return len(self._failures)


def _same(expected: str, supplied: str) -> bool:
    return hmac.compare_digest(expected.encode(), supplied.encode())


def _factor_matches(record: OrderRecord | None, lookup: OrderLookup) -> bool:
    # Always compare, even with no record, so the work done does not reveal
    # whether the order exists.
    if lookup.email is not None:
        supplied = lookup.email.lower()
        expected = record.customer_email.strip().lower() if record else ""
    else:
        supplied = re.sub(r"\s+", "", lookup.postcode or "").upper()
        expected = re.sub(r"\s+", "", record.postcode).upper() if record else ""
    matched = _same(expected, supplied)
    return record is not None and matched


class GetOrderStatusTool:
    spec = ToolSpec(
        name=ORDER_TOOL_NAME,
        description=(
            "Check the fulfilment status of a customer's order. Needs the order "
            "number and either the email on the order or the delivery postcode, "
            "exactly as the customer gave them. Do not guess these values."
        ),
        input_model=OrderLookup,
        output_model=OrderStatusOutput,
        required_capability=ORDER_CAPABILITY,
        timeout_seconds=4.0,
        max_attempts=2,
        integration_type=INTEGRATION_TYPE,
    )

    def __init__(
        self, source: OrderSource, *, limiter: VerificationLimiter | None = None
    ) -> None:
        self._source = source
        self._limiter = limiter or VerificationLimiter()

    async def run(
        self,
        context: ExecutionContext,
        arguments: OrderLookup,
        *,
        integration: IntegrationBinding,
    ) -> OrderStatusOutput:
        conversation_id = context.conversation_id
        if conversation_id is None:
            raise ToolValidationError("invalid_context")
        organisation_id = context.organisation_id
        if self._limiter.is_locked(organisation_id, conversation_id):
            raise ToolValidationError("permission_denied")

        record = await self._source.lookup(
            binding=integration, order_number=arguments.order_number
        )
        if record is not None:
            try:
                ensure_same_tenant(context, record.organisation_id)
            except ToolValidationError:
                self._limiter.record_failure(organisation_id, conversation_id)
                raise
            if record.order_number.strip() != arguments.order_number:
                record = None
        if not _factor_matches(record, arguments) or record is None:
            self._limiter.record_failure(organisation_id, conversation_id)
            return OrderStatusOutput(found=False, order=None)
        if record.status not in _STATUSES:
            raise ToolValidationError("invalid_output")
        self._limiter.clear(organisation_id, conversation_id)
        return OrderStatusOutput(
            found=True,
            order=OrderSummary(
                order_number=record.order_number,
                status=record.status,
                placed_on=record.placed_on,
                shipped_on=record.shipped_on,
                carrier=record.carrier,
                tracking_number=record.tracking_number,
                estimated_delivery=record.estimated_delivery,
                item_count=record.item_count,
            ),
        )
