"""Helpers for the hop-2 (planner -> support agent) tests (Task 8.04).

The planner signs with ``agent_contracts``; these helpers do the same so a test uses the
real wire format. No network, no AWS: the LLM provider and retriever are fakes.
"""

from __future__ import annotations

import json
import time
import uuid

import httpx
from agent_contracts.signing import (
    KEY_ID_HEADER,
    NONCE_HEADER,
    SIGNATURE_HEADER,
    TIMESTAMP_HEADER,
    sign_request,
)

from src.infrastructure.config import Settings
from src.main import create_app
from src.modules.llm.dependencies import get_llm_provider
from tests.conftest import INTERNAL_TOKEN

HOP2_KEY = "planner-to-agent-key-0123456789abcdef"
HOP2_KEY_B = "planner-to-agent-key-b-0123456789abcdef"
INVOKE_PATH = "/api/v1/agent/invoke"
DESCRIPTOR_PATH = "/api/v1/agent/descriptor"
AGENT_ID = "customer-support-agent"
ORG_ID = "11111111-1111-1111-1111-111111111111"
SUPPORT_CAPABILITIES = [
    "knowledge.view",
    "tools.create_support_ticket",
    "tools.get_order_status",
    "tools.get_product_information",
]


def make_settings(**over) -> Settings:
    values = dict(
        ai_debug=True,
        internal_token=INTERNAL_TOKEN,
        bedrock_model_id="us.anthropic.claude-sonnet-test-v1:0",
        bedrock_region="eu-west-2",
        graph_max_generation_attempts=2,
        planner_to_agent_keys={"k1": HOP2_KEY},
    )
    values.update(over)
    return Settings(**values)


def hop2_headers(
    body: bytes = b"",
    *,
    path: str = INVOKE_PATH,
    method: str = "POST",
    key: str = HOP2_KEY,
    key_id: str = "k1",
    nonce: str | None = None,
    ts: int | None = None,
) -> dict[str, str]:
    ts = int(time.time()) if ts is None else ts
    nonce = nonce or uuid.uuid4().hex
    headers = {
        KEY_ID_HEADER: key_id,
        TIMESTAMP_HEADER: str(ts),
        NONCE_HEADER: nonce,
        SIGNATURE_HEADER: sign_request(
            secret=key, method=method, path=path, timestamp=ts, nonce=nonce, body=body
        ),
    }
    if body:
        headers["content-type"] = "application/json"
    return headers


def agent_request(**over) -> dict:
    """A valid contract-v1 ``AgentRequest`` body as the planner would send it."""
    data = {
        "contract_version": "1.0",
        "execution_id": str(uuid.uuid4()),
        "root_execution_id": str(uuid.uuid4()),
        "parent_execution_id": None,
        "correlation_id": "corr-hop2-1",
        "agent_id": AGENT_ID,
        "context": {
            "organisation_id": ORG_ID,
            "user_id": None,
            "agent_version": 3,
            "conversation_id": str(uuid.uuid4()),
            "allowed_capabilities": ["agents.execute", "knowledge.view"],
            "knowledge_base_ids": [],
            "embedding_model_key": "",
            "agent_config": {
                "instructions": "You are a helpful e-commerce support agent.",
                "escalation_enabled": True,
                "max_response_characters": 2000,
            },
        },
        "budget": {
            "max_delegation_depth": 0,
            "remaining_llm_calls": 3,
            "remaining_tool_calls": 4,
            "max_tool_rounds": 2,
            "deadline_epoch_ms": int((time.time() + 30) * 1000),
        },
        "message": "Where is my order?",
        "task_payload": None,
    }
    data.update(over)
    return data


def build_app(settings: Settings, provider, retriever=None):
    app = create_app(settings=settings)
    app.dependency_overrides[get_llm_provider] = lambda: provider
    if retriever is not None:
        app.state.retriever = retriever
    return app


def client_for(app) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://agent.test"
    )


async def invoke(client: httpx.AsyncClient, payload: dict | None = None, **hdr):
    body = json.dumps(agent_request() if payload is None else payload).encode()
    return await client.post(
        INVOKE_PATH, content=body, headers=hop2_headers(body, **hdr)
    )


async def describe(client: httpx.AsyncClient, **hdr):
    return await client.get(
        DESCRIPTOR_PATH,
        headers=hop2_headers(b"", path=DESCRIPTOR_PATH, method="GET", **hdr),
    )
