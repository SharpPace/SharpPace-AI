"""POST /api/v1/orchestrate: the planner's only application endpoint (hop 1)."""

from __future__ import annotations

from agent_contracts.v1 import OrchestrateRequest, OrchestrateResponse
from fastapi import APIRouter
from pydantic import ValidationError
from starlette.requests import Request

from src.infrastructure.auth import verify_hop1
from src.modules.common.exceptions import ValidationFailedError
from src.modules.orchestration.service import orchestrate

router = APIRouter()


@router.post("/orchestrate", response_model=OrchestrateResponse)
async def orchestrate_route(request: Request) -> OrchestrateResponse:
    body = await verify_hop1(request)
    try:
        payload = OrchestrateRequest.model_validate_json(body)
    except ValidationError as exc:
        raise ValidationFailedError("Invalid request payload.") from exc
    state = request.app.state
    return await orchestrate(
        payload,
        settings=state.settings,
        registry=state.registry,
        planner=state.planner,
        invoker=state.invoker,
    )
