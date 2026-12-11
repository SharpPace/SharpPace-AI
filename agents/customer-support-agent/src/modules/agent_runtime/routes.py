"""Hop-2 routes: GET /agent/descriptor and POST /agent/invoke (Task 8.04)."""

from __future__ import annotations

import time
from typing import Annotated

from agent_contracts.v1 import (
    AGENT_DESCRIPTOR_PATH,
    AGENT_INVOKE_PATH,
    CONTRACT_VERSION,
    AgentDescriptor,
    AgentRequest,
    AgentResponse,
    ErrorEnvelope,
)
from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from starlette.requests import Request

from src.modules.agent_runtime.adapter import invoke_agent
from src.modules.agent_runtime.auth import verify_hop2
from src.modules.agent_runtime.descriptor import AGENT_ID, build_descriptor
from src.modules.common.exceptions import ValidationFailedError
from src.modules.knowledge.retrieval import Retriever
from src.modules.llm.dependencies import get_llm_provider
from src.modules.llm.provider import LLMProvider

router = APIRouter(tags=["agent-runtime"])
_PREFIX = "/api/v1"  # the parent router adds it


def get_retriever(request: Request) -> Retriever | None:
    return getattr(request.app.state, "retriever", None)


@router.get(
    AGENT_DESCRIPTOR_PATH.removeprefix(_PREFIX),
    response_model=AgentDescriptor,
    summary="Describe this agent",
)
async def descriptor(request: Request) -> AgentDescriptor:
    await verify_hop2(request)
    return build_descriptor()


@router.post(
    AGENT_INVOKE_PATH.removeprefix(_PREFIX),
    response_model=AgentResponse,
    summary="Invoke this agent (contract v1)",
)
async def invoke(
    request: Request,
    provider: Annotated[LLMProvider, Depends(get_llm_provider)],
    retriever: Annotated[Retriever | None, Depends(get_retriever)],
) -> AgentResponse | JSONResponse:
    body = await verify_hop2(request)
    try:
        payload = AgentRequest.model_validate_json(body)
    except ValidationError as exc:
        raise ValidationFailedError("Invalid request payload.") from exc
    if payload.agent_id != AGENT_ID:
        envelope = ErrorEnvelope(
            contract_version=CONTRACT_VERSION,
            error_code="agent_id_mismatch",
            message="This request is addressed to a different agent.",
            correlation_id=payload.correlation_id,
        )
        return JSONResponse(status_code=400, content=envelope.model_dump(mode="json"))
    return await invoke_agent(
        payload,
        provider=provider,
        settings=request.app.state.settings,
        retriever=retriever,
        now_ms=int(time.time() * 1000),
        tool_gateway=getattr(request.app.state, "tool_gateway", None),
        approval_sink=getattr(request.app.state, "approval_sink", None),
    )
