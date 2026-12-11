"""Read-only ``get_product_information`` tool (Task 8.06).

Platform-neutral: the tool talks to a ``ProductSource`` adapter. No concrete
e-commerce platform is chosen yet (an open decision), so no source is registered
in production and the tool is not offered to the model until one is.
"""

from __future__ import annotations

import uuid
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field

from src.modules.execution_context.schemas import ExecutionContext
from src.modules.tools.exceptions import ToolValidationError
from src.modules.tools.integrations import IntegrationBinding
from src.modules.tools.schemas import ToolSpec
from src.modules.tools.validator import ensure_same_tenant

PRODUCT_TOOL_NAME = "get_product_information"
PRODUCT_CAPABILITY = "tools.get_product_information"
# The integration type an organisation connects for catalogue lookups.
INTEGRATION_TYPE = "ecommerce"
MAX_PRODUCTS = 5
MAX_DESCRIPTION_CHARACTERS = 500
_AVAILABILITY = ("in_stock", "out_of_stock", "unknown")


class ProductRecord(BaseModel):
    """What a ProductSource returns. It carries the owning organisation so the
    tool can refuse any record that is not the caller's."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    organisation_id: uuid.UUID
    product_id: str
    name: str
    description: str = ""
    price: str | None = None
    currency: str | None = None
    availability: str = "unknown"


class ProductSource(Protocol):
    async def search(
        self, *, binding: IntegrationBinding, query: str, limit: int
    ) -> list[ProductRecord]: ...


class ProductQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=1, max_length=200)


class ProductItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_id: str
    name: str
    description: str
    price: str | None
    currency: str | None
    availability: Literal["in_stock", "out_of_stock", "unknown"]


class ProductOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    products: list[ProductItem]


class GetProductInformationTool:
    spec = ToolSpec(
        name=PRODUCT_TOOL_NAME,
        description=(
            "Look up product details (name, description, price, availability) "
            "from the business's connected store catalogue."
        ),
        input_model=ProductQuery,
        output_model=ProductOutput,
        required_capability=PRODUCT_CAPABILITY,
        timeout_seconds=4.0,
        max_attempts=2,
        integration_type=INTEGRATION_TYPE,
    )

    def __init__(self, source: ProductSource) -> None:
        self._source = source

    async def run(
        self,
        context: ExecutionContext,
        arguments: ProductQuery,
        *,
        integration: IntegrationBinding,
    ) -> ProductOutput:
        records = await self._source.search(
            binding=integration, query=arguments.query, limit=MAX_PRODUCTS
        )
        # Refuse the whole result if any record is not this organisation's.
        for record in records:
            ensure_same_tenant(context, record.organisation_id)
        items = []
        for record in records[:MAX_PRODUCTS]:
            if record.availability not in _AVAILABILITY:
                raise ToolValidationError("invalid_output")
            items.append(
                ProductItem(
                    product_id=record.product_id,
                    name=record.name,
                    description=record.description[:MAX_DESCRIPTION_CHARACTERS],
                    price=record.price,
                    currency=record.currency,
                    availability=record.availability,
                )
            )
        return ProductOutput(products=items)
