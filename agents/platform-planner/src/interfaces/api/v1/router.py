"""Mounts the v1 routes under /api/v1."""

from __future__ import annotations

from fastapi import APIRouter

from src.modules.agent_registry.routes import router as agents_router
from src.modules.orchestration.routes import router as orchestration_router

api_v1_router = APIRouter(prefix="/api/v1")
api_v1_router.include_router(orchestration_router)
api_v1_router.include_router(agents_router)
