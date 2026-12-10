"""POST /api/v1/agent/execute (Task 6.06)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.concurrency import run_in_threadpool
from starlette.requests import Request

from src.modules.agent.schemas import ExecuteResponse
from src.modules.agent.service import execute_agent
from src.modules.execution_context.dependencies import (
    SignedExecution,
    require_signed_execution,
)
from src.modules.llm.dependencies import get_llm_provider
from src.modules.llm.provider import LLMProvider

router = APIRouter(prefix="/agent", tags=["agent"])


@router.post(
    "/execute", response_model=ExecuteResponse, summary="Execute an agent turn"
)
async def execute(
    request: Request,
    signed: Annotated[SignedExecution, Depends(require_signed_execution)],
    provider: Annotated[LLMProvider, Depends(get_llm_provider)],
) -> ExecuteResponse:
    return await run_in_threadpool(
        execute_agent,
        context=signed.context,
        input_message=signed.input_message,
        provider=provider,
        settings=request.app.state.settings,
    )
