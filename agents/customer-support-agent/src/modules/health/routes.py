"""Liveness and readiness probes (Task 6.01). No auth, no provider calls."""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from starlette.requests import Request

router = APIRouter(tags=["health"])


@router.get("/health", summary="Liveness probe")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/health/ready", summary="Readiness probe")
async def ready(request: Request) -> JSONResponse:
    settings = request.app.state.settings
    configured = bool(
        settings.internal_token.get_secret_value().strip()
        and settings.bedrock_model_id
        and settings.bedrock_region
    )
    if not configured:
        return JSONResponse(status_code=503, content={"status": "not_ready"})
    return JSONResponse(status_code=200, content={"status": "ok"})
