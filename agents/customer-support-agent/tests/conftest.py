"""Shared fixtures for the AI service test suite.

These fixtures encode the public contract the Phase 6 implementation must meet:
the app factory, the internal-auth signing scheme (method + path + timestamp +
nonce + body), the execution-context body shape, and an overridable LLM provider
dependency. No test touches a real network or a real AWS account (the Bedrock
client is mocked at the boundary).
"""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from dataclasses import dataclass, field

import httpx
import pytest

# Imports from the (not-yet-implemented) application package. During the RED
# phase these raise ModuleNotFoundError: no module named 'src', which is the
# expected failure — the implementation does not exist yet.
from src.infrastructure.config import Settings
from src.main import create_app
from src.modules.llm.dependencies import get_llm_provider
from src.modules.llm.provider import LLMConfig, LLMMessage, LLMResult

INTERNAL_TOKEN = "test-internal-token-0123456789abcdef"  # noqa: S105 (test fixture)
EXECUTE_PATH = "/api/v1/agent/execute"


@pytest.fixture
def settings() -> Settings:
    """A Settings instance wired for tests (no real AWS, short replay window).

    llm_provider stays at its default ("bedrock"); the provider is replaced via
    the get_llm_provider dependency override, so no Bedrock client is built.
    """
    return Settings(
        ai_debug=True,
        internal_token=INTERNAL_TOKEN,
        context_max_age_seconds=30,
        bedrock_model_id="us.anthropic.claude-sonnet-test-v1:0",
        bedrock_region="eu-west-2",
        llm_max_output_tokens=512,
        llm_temperature=0.2,
        llm_top_p=0.9,
        llm_timeout_seconds=10,
        llm_max_retries=2,
        graph_max_generation_attempts=2,
        graph_recursion_limit=25,
    )


@dataclass
class FakeProvider:
    """Deterministic in-memory LLM provider used in place of Bedrock in tests."""

    reply: str = "Thank you for your enquiry. Your order is on its way."
    input_tokens: int = 11
    output_tokens: int = 13
    raise_exc: Exception | None = None
    calls: list[dict] = field(default_factory=list)

    def generate(
        self, *, system: str, messages: list[LLMMessage], config: LLMConfig
    ) -> LLMResult:
        self.calls.append({"system": system, "messages": messages, "config": config})
        if self.raise_exc is not None:
            raise self.raise_exc
        return LLMResult(
            text=self.reply,
            input_tokens=self.input_tokens,
            output_tokens=self.output_tokens,
            model_id=config.model_id,
            stop_reason="end_turn",
        )


@pytest.fixture
def fake_provider() -> FakeProvider:
    return FakeProvider()


@pytest.fixture
def app(settings: Settings, fake_provider: FakeProvider):
    application = create_app(settings=settings)
    application.dependency_overrides[get_llm_provider] = lambda: fake_provider
    return application


@pytest.fixture
async def client(app) -> httpx.AsyncClient:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://ai.test") as c:
        yield c


# --- Internal-auth signing helpers (mirror what Django will do) ---------------


def sign_body(
    body: bytes,
    *,
    token: str = INTERNAL_TOKEN,
    method: str = "POST",
    path: str = EXECUTE_PATH,
    timestamp: int | None = None,
    nonce: str = "nonce-abc-123",
) -> dict[str, str]:
    """Return the signed headers for a request, matching the verifier's scheme.

    Canonical: f"{METHOD}.{path}.{timestamp}.{nonce}.<sha256 of body>".
    """
    ts = int(time.time()) if timestamp is None else timestamp
    body_hash = hashlib.sha256(body).hexdigest()
    canonical = f"{method.upper()}.{path}.{ts}.{nonce}.{body_hash}".encode()
    signature = hmac.new(token.encode(), canonical, hashlib.sha256).hexdigest()
    return {
        "X-SharpPace-Timestamp": str(ts),
        "X-SharpPace-Nonce": nonce,
        "X-SharpPace-Signature": signature,
        "X-Correlation-ID": "corr-test-0001",
        "Content-Type": "application/json",
    }


def valid_context() -> dict:
    """A minimal valid execution-context body (as Django would sign it)."""
    return {
        "context": {
            "organisation_id": "11111111-1111-1111-1111-111111111111",
            "user_id": None,
            "agent_id": "22222222-2222-2222-2222-222222222222",
            "agent_version": 3,
            "conversation_id": "33333333-3333-3333-3333-333333333333",
            "allowed_capabilities": ["answer_enquiry"],
            "permission_context": {
                "membership_id": "44444444-4444-4444-4444-444444444444",
                "permissions": ["agents.execute"],
                "authorization_version": 1,
            },
            "correlation_id": "corr-test-0001",
            "agent_config": {
                "instructions": "You are a helpful e-commerce support agent.",
                "escalation_enabled": True,
                "max_response_characters": 2000,
            },
        },
        "input": {"message": "Where is my order?"},
    }


def signed_request(body_obj: dict | None = None, **sign_kwargs):
    """Serialise a body and return (body_bytes, headers) ready to POST."""
    body = json.dumps(body_obj if body_obj is not None else valid_context()).encode()
    headers = sign_body(body, **sign_kwargs)
    return body, headers
