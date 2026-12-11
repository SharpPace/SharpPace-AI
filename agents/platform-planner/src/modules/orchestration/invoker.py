"""Hop 2: a signed delegation call from the planner to one specialist agent.

Failures map to fixed codes. The call duration is bounded by the request's execution
budget; transport, signing and the response-size cap live in ``SignedAgentClient``.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Mapping

import httpx
from agent_contracts.v1 import AGENT_INVOKE_PATH, AgentRequest, AgentResponse
from pydantic import ValidationError

from src.modules.agent_registry.registry import AgentEntry
from src.modules.orchestration.budget import seconds_remaining
from src.modules.orchestration.signed_client import (
    AgentInvocationError,
    SignedAgentClient,
)

__all__ = ["AGENT_INVOKE_PATH", "AgentInvocationError", "AgentInvoker"]


class AgentInvoker:
    def __init__(
        self,
        *,
        client: httpx.AsyncClient,
        signing_keys: Mapping[str, str],
        signing_key_id: str,
        max_response_bytes: int,
        clock_ms: Callable[[], int] = lambda: int(time.time() * 1000),
        clock_seconds: Callable[[], int] = lambda: int(time.time()),
    ) -> None:
        self._transport = SignedAgentClient(
            client=client,
            signing_keys=signing_keys,
            signing_key_id=signing_key_id,
            max_response_bytes=max_response_bytes,
            clock_seconds=clock_seconds,
        )
        self._key_id = signing_key_id
        self._clock_ms = clock_ms

    async def invoke(self, entry: AgentEntry, request: AgentRequest) -> AgentResponse:
        remaining = seconds_remaining(request.budget, now_ms=self._clock_ms())
        if remaining <= 0:
            raise AgentInvocationError("deadline_exceeded")
        raw = await self._transport.call(
            entry,
            method="POST",
            path=AGENT_INVOKE_PATH,
            body=request.model_dump_json().encode(),
            timeout_seconds=remaining,
        )
        return self._parse(raw, request)

    @staticmethod
    def _parse(raw: bytes, request: AgentRequest) -> AgentResponse:
        try:
            parsed = AgentResponse.model_validate(json.loads(raw))
        except (ValueError, ValidationError) as exc:
            raise AgentInvocationError("agent_invalid_response") from exc
        if (
            parsed.agent_id != request.agent_id
            or parsed.execution_id != request.execution_id
        ):
            raise AgentInvocationError("agent_invalid_response")
        return parsed
