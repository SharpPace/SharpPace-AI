"""FastAPI application factory for the AI service (Task 6.01).

No module-level ``app = create_app()``: uvicorn invokes
``--factory src.main:create_app`` so importing this module never triggers
Settings() or logging side effects.
"""

from __future__ import annotations

import logging

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.requests import Request

from src.infrastructure.config import Settings, get_settings
from src.infrastructure.internal_auth import InMemoryNonceStore, NonceStore
from src.infrastructure.logging import configure_logging
from src.infrastructure.middleware import CorrelationIdMiddleware
from src.interfaces.api.v1.router import api_v1_router
from src.modules.common.exceptions import DomainError
from src.modules.health.routes import router as health_router

logger = logging.getLogger("ai.app")


def create_app(
    settings: Settings | None = None,
    *,
    nonce_store: NonceStore | None = None,
) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.ai_debug)

    app = FastAPI(
        title="SharpPace AI Service",
        version="0.1.0",
        docs_url="/docs" if settings.ai_debug else None,
        redoc_url=None,
        openapi_url="/openapi.json" if settings.ai_debug else None,
    )
    app.state.settings = settings
    app.state.nonce_store = (
        nonce_store if nonce_store is not None else InMemoryNonceStore()
    )
    app.add_middleware(CorrelationIdMiddleware)

    @app.exception_handler(DomainError)
    async def _domain_error_handler(_: Request, exc: DomainError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.message, "code": exc.code},
        )

    @app.exception_handler(RequestValidationError)
    async def _validation_error_handler(
        _: Request, _exc: RequestValidationError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={"detail": "Invalid request payload.", "code": "validation_error"},
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http_error_handler(
        _: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": str(exc.detail), "code": "http_error"},
        )

    @app.exception_handler(Exception)
    async def _unhandled_error_handler(_: Request, exc: Exception) -> JSONResponse:
        logger.exception("unhandled_exception", exc_info=exc)
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error.", "code": "internal_error"},
        )

    app.include_router(health_router)
    app.include_router(api_v1_router)
    return app
