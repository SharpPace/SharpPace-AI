"""Shared fixtures for the platform-planner tests (Task 8.02).

No test touches a real network, Redis or LLM. The specialist agent is an
``httpx.MockTransport``; the nonce store is in memory.
"""

from __future__ import annotations

import json
import time
import uuid
from dataclasses import dataclass, field
from typing import Callable

import httpx
import pytest
from agent_contracts.signing import (
    KEY_ID_HEADER,
    NONCE_HEADER,
    SIGNATURE_HEADER,
    TIMESTAMP_HEADER,
    sign_request,
)

from src.infrastructure.config import Settings
from src.main import create_app

HOP1_KEY = "django-to-planner-key-0123456789abcdef"
HOP2_KEY = "planner-to-agent-key-0123456789abcdef"
ORCHESTRATE_PATH = "/api/v1/orchestrate"
AGENT_INVOKE_PATH = "/api/v1/agent/invoke"
SUPPORT = "customer-support-agent"
ORG_ID = str(uuid.uuid4())


def make_settings(**over) -> Settings:
    values = dict(
        django_to_planner_keys={"k1": HOP1_KEY},
        planner_to_agent_keys={"k1": HOP2_KEY},
        customer_support_agent_url="http://customer-support-agent:8000",
    )
    values.update(over)
    return Settings(**values)


def context_data(**over) -> dict:
    data = {
        "organisation_id": ORG_ID,
        "user_id": None,
        "agent_version": 3,
        "conversation_id": str(uuid.uuid4()),
        "allowed_capabilities": [
            "knowledge.view",
            "tools.get_order_status",
            "tools.issue_refund",
            "billing.refund",
            "agents.execute",
        ],
        "knowledge_base_ids": [str(uuid.uuid4())],
        "embedding_model_key": "titan-v2@1024",
        "agent_config": {
            "instructions": "Help customers politely.",
            "escalation_enabled": True,
            "max_response_characters": 2000,
        },
    }
    data.update(over)
    return data


def orchestrate_payload(**over) -> dict:
    data = {
        "contract_version": "1.0",
        "correlation_id": "corr-1",
        "context": context_data(),
        "message": "Where is my order?",
        "enabled_agent_ids": [SUPPORT],
        "target_agent_id": None,
        "task_payload": None,
    }
    data.update(over)
    return data


def agent_response_json(request_json: dict, **over) -> dict:
    """A valid AgentResponse that echoes the request's execution id."""
    data = {
        "contract_version": "1.0",
        "execution_id": request_json["execution_id"],
        "agent_id": request_json["agent_id"],
        "status": "completed",
        "answer": "Your order shipped yesterday.",
        "answer_status": "no_source",
        "citations": [],
        "escalation_required": False,
        "escalation_reason": None,
        "error_code": None,
        "telemetry": {
            "input_tokens": 12,
            "output_tokens": 8,
            "latency_ms": 90,
            "llm_calls": 1,
            "tool_calls": 0,
        },
    }
    data.update(over)
    return data


def hop_headers(
    body: bytes,
    *,
    path: str = ORCHESTRATE_PATH,
    key: str = HOP1_KEY,
    key_id: str = "k1",
    nonce: str | None = None,
    ts: int | None = None,
    method: str = "POST",
) -> dict[str, str]:
    ts = int(time.time()) if ts is None else ts
    nonce = nonce or uuid.uuid4().hex
    return {
        KEY_ID_HEADER: key_id,
        TIMESTAMP_HEADER: str(ts),
        NONCE_HEADER: nonce,
        SIGNATURE_HEADER: sign_request(
            secret=key, method=method, path=path, timestamp=ts, nonce=nonce, body=body
        ),
        "content-type": "application/json",
    }


@dataclass
class AgentStub:
    """Records every request the planner sends to the specialist agent."""

    handler: Callable[[httpx.Request, dict], httpx.Response] | None = None
    requests: list[httpx.Request] = field(default_factory=list)
    bodies: list[dict] = field(default_factory=list)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else {}
        self.requests.append(request)
        self.bodies.append(body)
        if self.handler is not None:
            return self.handler(request, body)
        return httpx.Response(200, json=agent_response_json(body))


@pytest.fixture
def agent() -> AgentStub:
    return AgentStub()


@pytest.fixture
def settings() -> Settings:
    return make_settings()


@pytest.fixture
def build_client(agent):
    """Return a factory so a test can pick its own Settings and agent behaviour."""

    def _build(settings: Settings | None = None) -> httpx.AsyncClient:
        app = create_app(
            settings or make_settings(), agent_transport=httpx.MockTransport(agent)
        )
        return httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://planner"
        )

    return _build


@pytest.fixture
def client(build_client) -> httpx.AsyncClient:
    return build_client()


async def post_orchestrate(
    client: httpx.AsyncClient, payload: dict | None = None, **hdr
):
    body = json.dumps(orchestrate_payload() if payload is None else payload).encode()
    return await client.post(
        ORCHESTRATE_PATH, content=body, headers=hop_headers(body, **hdr)
    )
