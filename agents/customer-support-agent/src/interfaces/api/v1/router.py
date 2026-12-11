"""Mount feature routers under /api/v1 (Task 6.01, 7.02b)."""

from __future__ import annotations

from fastapi import APIRouter

from src.modules.agent.routes import router as agent_router
from src.modules.agent_runtime.routes import router as agent_runtime_router
from src.modules.knowledge.verification.routes import router as domain_check_router

api_v1_router = APIRouter(prefix="/api/v1")
api_v1_router.include_router(agent_router)
api_v1_router.include_router(agent_runtime_router)
api_v1_router.include_router(domain_check_router)
