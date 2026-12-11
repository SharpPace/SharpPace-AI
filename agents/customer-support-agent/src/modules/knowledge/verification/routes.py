"""Signed internal route: Django asks the AI service to check one domain (Task
7.02b)."""

from __future__ import annotations

from fastapi import APIRouter, Request
from pydantic import ValidationError

from src.modules.common.exceptions import ValidationFailedError
from src.modules.common.signed_request import verify_signed_body
from src.modules.knowledge.ingestion.crawl import PinnedFetcher
from src.modules.knowledge.verification.checker import check_domain_token
from src.modules.knowledge.verification.schemas import (
    DomainCheckRequest,
    DomainCheckResponse,
)

router = APIRouter(prefix="/knowledge/internal", tags=["knowledge-internal"])


@router.post("/domain-checks", response_model=DomainCheckResponse)
async def check_domain(request: Request) -> DomainCheckResponse:
    body = await verify_signed_body(request)
    try:
        payload = DomainCheckRequest.model_validate_json(body or b"{}")
    except ValidationError as exc:
        raise ValidationFailedError("invalid domain check request") from exc
    fetcher = PinnedFetcher(
        timeout_s=request.app.state.settings.ingest_per_request_timeout_s
    )
    return await check_domain_token(
        domain=payload.domain, token=payload.token, fetcher=fetcher
    )
