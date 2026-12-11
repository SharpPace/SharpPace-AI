"""POST /api/v1/agent/execute (Tasks 6.06, 7.06/7.08)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from starlette.requests import Request

from src.modules.agent.schemas import ExecuteResponse
from src.modules.agent.service import execute_agent
from src.modules.execution_context.dependencies import (
    SignedExecution,
    require_signed_execution,
)
from src.modules.knowledge.retrieval import Retriever
from src.modules.llm.dependencies import get_llm_provider
from src.modules.llm.provider import LLMProvider

router = APIRouter(prefix="/agent", tags=["agent"])


def get_retriever(request: Request) -> Retriever | None:
    return getattr(request.app.state, "retriever", None)


@router.post(
    "/execute", response_model=ExecuteResponse, summary="Execute an agent turn"
)
async def execute(
    request: Request,
    signed: Annotated[SignedExecution, Depends(require_signed_execution)],
    provider: Annotated[LLMProvider, Depends(get_llm_provider)],
    retriever: Annotated[Retriever | None, Depends(get_retriever)],
) -> ExecuteResponse:
    return await execute_agent(
        context=signed.context,
        input_message=signed.input_message,
        provider=provider,
        settings=request.app.state.settings,
        retriever=retriever,
    )
