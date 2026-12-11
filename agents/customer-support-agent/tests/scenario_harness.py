"""Harness for the Task 8.12 Phase 8 scenario suite.

Everything real except the outside world: the signed hop-2 route, the LangGraph agent,
the gateway, the validator, the tools and the response guard all run as in production.
Only the LLM (scripted), the commerce platform sources, the ticket sink, the approval
sink and the Django integration lookup are fakes.
"""

from __future__ import annotations

import asyncio
import datetime
import json
import logging
import time
import uuid

from src.main import create_app
from src.modules.llm.dependencies import get_llm_provider
from src.modules.tools.approval import ApprovalReceipt, ApprovalRequest
from src.modules.tools.composition import ToolSources
from src.modules.tools.order_status import OrderRecord
from src.modules.tools.product_information import ProductRecord
from src.modules.tools.support_ticket import TicketRef
from tests.hop2 import (
    INVOKE_PATH,
    ORG_ID,
    agent_request,
    client_for,
    hop2_headers,
    make_settings,
)
from tests.tool_helpers import FakeResolver, make_binding

ORG = uuid.UUID(ORG_ID)
OTHER_ORG = uuid.UUID("22222222-2222-2222-2222-222222222222")
CUSTOMER_EMAIL = "pat.customer@example.org"
CUSTOMER_POSTCODE = "AB1 2CD"
PRODUCT_CAP = "tools.get_product_information"
ORDER_CAP = "tools.get_order_status"
TICKET_CAP = "tools.create_support_ticket"
ALL_TOOL_CAPS = [PRODUCT_CAP, ORDER_CAP, TICKET_CAP]


def product(org=ORG, **over) -> ProductRecord:
    values = dict(
        organisation_id=org,
        product_id="sku-1",
        name="Blue Mug",
        description="A sturdy blue mug.",
        price="9.99",
        currency="GBP",
        availability="in_stock",
    )
    values.update(over)
    return ProductRecord(**values)


def order(org=ORG, **over) -> OrderRecord:
    values = dict(
        organisation_id=org,
        order_number="1001",
        customer_email=CUSTOMER_EMAIL,
        postcode=CUSTOMER_POSTCODE,
        status="shipped",
        placed_on=datetime.date(2026, 12, 1),
        shipped_on=datetime.date(2026, 12, 3),
        carrier="Royal Mail",
        tracking_number="RM123456789GB",
        estimated_delivery=datetime.date(2026, 12, 6),
        item_count=2,
    )
    values.update(over)
    return OrderRecord(**values)


class FakeProductSource:
    def __init__(self, records=None, delay=0.0):
        self.records = records if records is not None else (lambda b, q: [product()])
        self.delay = delay
        self.calls: list[dict] = []

    async def search(self, *, binding, query, limit):
        self.calls.append({"query": query, "org": binding.organisation_id})
        if self.delay:
            await asyncio.sleep(self.delay)
        return self.records(binding, query)


class FakeOrderSource:
    def __init__(self, records=None):
        self.records = records or (lambda b, n: order() if n == "1001" else None)
        self.calls: list[str] = []

    async def lookup(self, *, binding, order_number):
        self.calls.append(order_number)
        return self.records(binding, order_number)


class FakeTicketSink:
    def __init__(self):
        self.open: dict[tuple, TicketRef] = {}
        self.calls = 0

    async def create_if_none_open(
        self,
        *,
        organisation_id,
        conversation_id,
        category,
        priority,
        summary,
        correlation_id,
    ):
        self.calls += 1
        key = (organisation_id, conversation_id)
        if key in self.open:
            return self.open[key], False
        ref = TicketRef(
            ticket_id=f"TCK-{len(self.open) + 1}",
            organisation_id=organisation_id,
            conversation_id=conversation_id,
            status="open",
        )
        self.open[key] = ref
        return ref, True


class FakeApprovalSink:
    def __init__(self):
        self.requests: list[ApprovalRequest] = []

    async def submit(self, request):
        self.requests.append(request)
        return ApprovalReceipt(
            request_id="APR-1",
            organisation_id=request.organisation_id,
            status="pending",
        )


class Scenario:
    """One running agent app wired with fake sources."""

    def __init__(self, *, binding_over=None, product_source=None, order_source=None):
        self.product = product_source or FakeProductSource()
        self.order = order_source or FakeOrderSource()
        self.ticket = FakeTicketSink()
        self.approval = FakeApprovalSink()
        self.resolver = FakeResolver(
            binding=lambda org: make_binding(
                org, integration_type="ecommerce", **(binding_over or {})
            )
        )
        self.app = create_app(
            make_settings(),
            tool_sources=ToolSources(
                product=self.product,
                order=self.order,
                ticket=self.ticket,
                approval=self.approval,
            ),
            integration_resolver=self.resolver,
        )
        self._provider = None
        self.app.dependency_overrides[get_llm_provider] = lambda: self._provider
        self.conversation_id = str(uuid.uuid4())

    async def invoke(
        self,
        provider,
        *,
        message="Hello",
        capabilities=None,
        budget=None,
        conversation_id=None,
    ) -> dict:
        self._provider = provider
        request = agent_request(message=message)
        request["context"]["allowed_capabilities"] = [
            "agents.execute",
            "knowledge.view",
            *(ALL_TOOL_CAPS if capabilities is None else capabilities),
        ]
        request["context"]["conversation_id"] = conversation_id or self.conversation_id
        request["budget"].update(budget or {})
        body = json.dumps(request).encode()
        response = await client_for(self.app).post(
            INVOKE_PATH, content=body, headers=hop2_headers(body)
        )
        assert response.status_code == 200, response.text
        return response.json()


def log_text(caplog) -> str:
    """Everything the service logged, as one string, for leak checks."""
    parts = []
    for record in caplog.records:
        parts.append(record.getMessage())
        parts.append(json.dumps(getattr(record, "extra_fields", {}), default=str))
        if record.exc_text:
            parts.append(record.exc_text)
    return "\n".join(parts)


def now_plus_ms(seconds: float) -> int:
    return int((time.time() + seconds) * 1000)


def setup_logging(caplog):
    caplog.set_level(logging.DEBUG)
