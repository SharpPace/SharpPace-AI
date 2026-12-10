"""Mount feature routers under /api/v1 (Task 6.01)."""

from __future__ import annotations

from fastapi import APIRouter

from src.modules.agent.routes import router as agent_router

api_v1_router = APIRouter(prefix="/api/v1")
api_v1_router.include_router(agent_router)
