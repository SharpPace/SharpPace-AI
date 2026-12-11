"""GET /api/v1/agents and POST /api/v1/agents/probe (hop 1, signed)."""

from __future__ import annotations

from agent_contracts.v1 import CONTRACT_VERSION, CatalogueResponse
from fastapi import APIRouter
from starlette.requests import Request

from src.infrastructure.auth import verify_hop1

router = APIRouter()


def _catalogue(request: Request) -> CatalogueResponse:
    return CatalogueResponse(
        contract_version=CONTRACT_VERSION,
        agents=request.app.state.registry.describe(),
    )


@router.get("/agents", response_model=CatalogueResponse)
async def list_agents(request: Request) -> CatalogueResponse:
    await verify_hop1(request)
    return _catalogue(request)


@router.post("/agents/probe", response_model=CatalogueResponse)
async def probe_agents(request: Request) -> CatalogueResponse:
    await verify_hop1(request)
    await request.app.state.prober.probe_all()
    return _catalogue(request)
