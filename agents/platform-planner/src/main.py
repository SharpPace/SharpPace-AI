"""FastAPI application factory for the platform planner (Task 8.02).

No module-level ``app = create_app()``: run with
``uvicorn --factory src.main:create_app`` so importing this module never reads
settings or starts logging.
"""

from __future__ import annotations

import logging
import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager

import httpx
from agent_contracts.replay import InMemoryNonceStore, NonceStore, RedisNonceStore
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.requests import Request

from src.infrastructure.config import Settings, get_settings
from src.infrastructure.logging import configure_logging
from src.interfaces.api.v1.router import api_v1_router
from src.modules.agent_registry.health import AgentHealthTracker
from src.modules.agent_registry.prober import AgentProber
from src.modules.agent_registry.registry import AgentRegistry
from src.modules.common.exceptions import DomainError
from src.modules.health.routes import router as health_router
from src.modules.orchestration.invoker import AgentInvoker
from src.modules.planner.deterministic import DeterministicPlanner

logger = logging.getLogger("planner.app")


def _default_nonce_store(settings: Settings) -> NonceStore:
    if settings.nonce_redis_url is None:
        return InMemoryNonceStore()  # dev and single-process tests only
    import redis

    client = redis.Redis.from_url(settings.nonce_redis_url.get_secret_value())
    return RedisNonceStore(client, key_prefix="planner-nonce")


def _signing_key_id(settings: Settings) -> str:
    return (
        settings.planner_to_agent_signing_key_id or sorted(settings.hop2_secrets())[0]
    )


def create_app(
    settings: Settings | None = None,
    *,
    nonce_store: NonceStore | None = None,
    agent_transport: httpx.AsyncBaseTransport | None = None,
    health_clock: Callable[[], float] = time.monotonic,
) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.planner_debug)
    client = httpx.AsyncClient(transport=agent_transport)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        await client.aclose()

    app = FastAPI(
        title="SharpPace Platform Planner",
        version="0.1.0",
        docs_url="/docs" if settings.planner_debug else None,
        redoc_url=None,
        openapi_url="/openapi.json" if settings.planner_debug else None,
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.nonce_store = nonce_store or _default_nonce_store(settings)
    health = AgentHealthTracker(
        failure_threshold=settings.agent_failure_threshold,
        cooldown_seconds=settings.agent_cooldown_seconds,
        clock=health_clock,
    )
    registry = AgentRegistry.from_settings(settings, health=health)
    app.state.registry = registry
    app.state.planner = DeterministicPlanner()
    keys = settings.hop2_secrets()
    key_id = _signing_key_id(settings)
    max_bytes = settings.max_agent_response_bytes
    app.state.invoker = AgentInvoker(
        client=client,
        signing_keys=keys,
        signing_key_id=key_id,
        max_response_bytes=max_bytes,
    )
    app.state.prober = AgentProber(
        client=client,
        signing_keys=keys,
        signing_key_id=key_id,
        max_response_bytes=max_bytes,
        registry=registry,
    )

    @app.exception_handler(DomainError)
    async def _domain_error(_: Request, exc: DomainError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.message, "code": exc.code},
        )

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_: Request, __: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={"detail": "Invalid request payload.", "code": "validation_error"},
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": str(exc.detail), "code": "http_error"},
        )

    @app.exception_handler(Exception)
    async def _unhandled(_: Request, exc: Exception) -> JSONResponse:
        logger.error(
            "unhandled_exception", extra={"extra_fields": {"type": type(exc).__name__}}
        )
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error.", "code": "internal_error"},
        )

    app.include_router(health_router)
    app.include_router(api_v1_router)
    return app
