"""Tasks 6.02/6.03/6.06/6.08 — the POST /api/v1/agent/execute endpoint.

Covers the 6.08 matrix end to end: valid context, auth failure, invalid context,
missing/invalid agent config, provider timeout, and the execution limit. The LLM
provider is the FakeProvider injected via dependency override (see conftest).
"""

from __future__ import annotations

import json
import logging
from contextlib import contextmanager

import httpx
import pytest

from src.infrastructure.logging import JsonFormatter
from src.modules.llm.dependencies import get_llm_provider
from src.modules.llm.exceptions import ProviderTimeout
from tests.conftest import FakeProvider, sign_body, signed_request, valid_context

EXECUTE_URL = "/api/v1/agent/execute"


@pytest.mark.integration
async def test_valid_signed_request_succeeds(client):
    """A correctly signed request returns an answer and execution metadata."""
    body, headers = signed_request()
    resp = await client.post(EXECUTE_URL, content=body, headers=headers)
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["status"] == "succeeded"
    assert data["output"]["escalate"] is False
    assert data["output"]["message"]
    assert data["execution_id"]
    assert data["history"]["agent_version"] == 3
    assert data["history"]["input_tokens"] >= 0


@pytest.mark.integration
@pytest.mark.security
async def test_unsigned_request_is_rejected(client):
    """A request with no signature headers is rejected with 401."""
    resp = await client.post(
        EXECUTE_URL,
        content=json.dumps(valid_context()).encode(),
        headers={"Content-Type": "application/json"},
    )
    assert resp.status_code == 401
    assert "code" in resp.json()


@pytest.mark.integration
@pytest.mark.security
async def test_bad_signature_is_rejected(client):
    """A tampered body (signature no longer matches) is rejected with 401."""
    body, headers = signed_request()
    tampered = body.replace(b"Where is my order?", b"Give me a refund now")
    resp = await client.post(EXECUTE_URL, content=tampered, headers=headers)
    assert resp.status_code == 401


@pytest.mark.integration
@pytest.mark.security
async def test_expired_request_is_rejected(client):
    """A stale timestamp (outside the replay window) is rejected with 401."""
    body, headers = signed_request(timestamp=1_000_000)  # far in the past
    resp = await client.post(EXECUTE_URL, content=body, headers=headers)
    assert resp.status_code == 401


@pytest.mark.integration
@pytest.mark.security
async def test_invalid_context_is_rejected_with_422(client):
    """A signed body whose context is missing a required id fails validation (422)."""
    payload = valid_context()
    del payload["context"]["agent_id"]
    body, headers = signed_request(payload)
    resp = await client.post(EXECUTE_URL, content=body, headers=headers)
    assert resp.status_code == 422


@pytest.mark.integration
async def test_missing_agent_config_is_rejected(client):
    """Without agent configuration there is nothing to execute: validation error."""
    payload = valid_context()
    del payload["context"]["agent_config"]
    body, headers = signed_request(payload)
    resp = await client.post(EXECUTE_URL, content=body, headers=headers)
    assert resp.status_code == 422


@pytest.mark.integration
async def test_provider_timeout_escalates_gracefully(client, app):
    """A provider timeout returns 200 with escalate=true and a failed status."""
    app.dependency_overrides[get_llm_provider] = lambda: FakeProvider(
        raise_exc=ProviderTimeout("timed out")
    )
    body, headers = signed_request()
    resp = await client.post(EXECUTE_URL, content=body, headers=headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "failed"
    assert data["output"]["escalate"] is True
    assert data["output"]["escalation_reason"]


@pytest.mark.integration
async def test_execution_limit_escalates(client, app):
    """Repeated invalid output hits the generation cap and escalates."""
    app.dependency_overrides[get_llm_provider] = lambda: FakeProvider(reply="")
    body, headers = signed_request()
    resp = await client.post(EXECUTE_URL, content=body, headers=headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "escalated"
    assert data["output"]["escalate"] is True


@pytest.mark.integration
@pytest.mark.security
async def test_oversized_body_is_rejected_with_413(client):
    """A body larger than the configured limit is rejected before processing."""
    payload = valid_context()
    payload["input"]["message"] = "x" * 200_000  # raw body exceeds the 131072-byte cap
    body, headers = signed_request(payload)
    resp = await client.post(EXECUTE_URL, content=body, headers=headers)
    assert resp.status_code == 413
    assert resp.json()["code"] == "payload_too_large"


@pytest.mark.integration
@pytest.mark.security
async def test_replayed_request_is_rejected(client):
    """Re-sending an identical signed request (same nonce) is rejected as a replay."""
    body, headers = signed_request()
    first = await client.post(EXECUTE_URL, content=body, headers=headers)
    assert first.status_code == 200
    second = await client.post(EXECUTE_URL, content=body, headers=headers)
    assert second.status_code == 401


@pytest.mark.integration
@pytest.mark.security
async def test_response_contains_no_secret_material(client):
    """The response never echoes the internal token or any credential field."""
    body, headers = signed_request()
    resp = await client.post(EXECUTE_URL, content=body, headers=headers)
    text = resp.text.lower()
    assert "internal_token" not in text
    assert "x-sharppace-signature" not in text
    assert headers["X-SharpPace-Signature"].lower() not in text


@pytest.mark.integration
@pytest.mark.security
async def test_unknown_top_level_request_field_is_rejected_with_422(client):
    """E15: an extra top-level key in the signed body is a validation error."""
    payload = valid_context()
    payload["debug"] = True
    body, headers = signed_request(payload)
    resp = await client.post(EXECUTE_URL, content=body, headers=headers)
    assert resp.status_code == 422
    assert resp.json()["code"] == "validation_error"


@pytest.mark.integration
@pytest.mark.security
async def test_context_without_agents_execute_permission_is_forbidden(client):
    """E18 (D-6): a signed context lacking agents.execute is refused with 403."""
    payload = valid_context()
    payload["context"]["permission_context"]["permissions"] = ["conversations.read"]
    body, headers = signed_request(payload)
    resp = await client.post(EXECUTE_URL, content=body, headers=headers)
    assert resp.status_code == 403
    assert resp.json()["code"] == "forbidden"


@pytest.mark.integration
async def test_recursion_limit_returns_failed_escalation(client, app):
    """L1: a runaway graph (step limit reached) ends as a safe failed escalation."""
    app.state.settings = app.state.settings.model_copy(
        update={"graph_recursion_limit": 5, "graph_max_generation_attempts": 5}
    )
    app.dependency_overrides[get_llm_provider] = lambda: FakeProvider(reply="")
    body, headers = signed_request()
    resp = await client.post(EXECUTE_URL, content=body, headers=headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "failed"
    assert data["output"]["escalate"] is True
    assert data["history"]["error_category"] == "graph_recursion_limit"
    assert "passing you to a human colleague" in data["output"]["message"]


@pytest.mark.integration
@pytest.mark.security
async def test_escalation_message_is_the_fallback_not_model_text(client, app):
    """L2: the customer sees the fallback; the model's reason stays internal."""
    app.dependency_overrides[get_llm_provider] = lambda: FakeProvider(
        reply="ESCALATE: secret internal reason"
    )
    body, headers = signed_request()
    resp = await client.post(EXECUTE_URL, content=body, headers=headers)
    data = resp.json()
    assert data["output"]["escalate"] is True
    assert "passing you to a human colleague" in data["output"]["message"]
    assert "secret internal reason" not in data["output"]["message"]


@pytest.mark.integration
@pytest.mark.security
async def test_customer_message_and_answer_are_not_stored_in_history(client, app):
    """L3: neither the customer message nor the answer text is in the response."""
    app.dependency_overrides[get_llm_provider] = lambda: FakeProvider(
        reply="Answer text here."
    )
    body, headers = signed_request()
    resp = await client.post(EXECUTE_URL, content=body, headers=headers)
    assert "Where is my order" not in resp.text
    assert "Answer text here" not in json.dumps(resp.json()["history"])


@pytest.mark.integration
async def test_history_records_the_configured_model_id(client, settings):
    """L4: the history names the Bedrock model id from settings."""
    body, headers = signed_request()
    resp = await client.post(EXECUTE_URL, content=body, headers=headers)
    assert resp.json()["history"]["model_id"] == settings.bedrock_model_id


@pytest.mark.integration
async def test_each_execution_gets_a_unique_id(client):
    """L5: two valid calls return different execution ids."""
    body1, headers1 = signed_request(nonce="nonce-l5-a")
    body2, headers2 = signed_request(nonce="nonce-l5-b")
    first = await client.post(EXECUTE_URL, content=body1, headers=headers1)
    second = await client.post(EXECUTE_URL, content=body2, headers=headers2)
    assert first.json()["execution_id"] != second.json()["execution_id"]


@pytest.mark.integration
async def test_escalation_disabled_through_the_route(client, app):
    """L6: with escalation disabled in the signed context, the marker is stripped."""
    payload = valid_context()
    payload["context"]["agent_config"]["escalation_enabled"] = False
    app.dependency_overrides[get_llm_provider] = lambda: FakeProvider(
        reply="ESCALATE: need help"
    )
    body, headers = signed_request(payload, nonce="nonce-l6")
    resp = await client.post(EXECUTE_URL, content=body, headers=headers)
    data = resp.json()
    assert data["status"] == "succeeded"
    assert data["output"]["escalate"] is False
    assert data["output"]["message"] == "need help"
    assert "ESCALATE" not in data["output"]["message"]


@pytest.mark.integration
async def test_history_carries_the_signed_context_identifiers(client):
    """L7: tenant, agent, correlation and version come from the signed context."""
    context = valid_context()["context"]
    body, headers = signed_request()
    resp = await client.post(EXECUTE_URL, content=body, headers=headers)
    history = resp.json()["history"]
    assert history["organisation_id"] == context["organisation_id"]
    assert history["agent_id"] == context["agent_id"]
    assert history["correlation_id"] == context["correlation_id"]
    assert history["agent_version"] == context["agent_version"]


@pytest.mark.integration
async def test_response_has_exactly_the_documented_top_level_keys(client):
    """L8: the response carries only execution_id, status, output and history."""
    body, headers = signed_request()
    resp = await client.post(EXECUTE_URL, content=body, headers=headers)
    assert set(resp.json().keys()) == {"execution_id", "status", "output", "history"}


@pytest.mark.integration
@pytest.mark.security
async def test_unexpected_error_is_opaque_500(app):
    """L9: an unexpected exception returns a generic 500; its text does not leak."""
    app.dependency_overrides[get_llm_provider] = lambda: FakeProvider(
        raise_exc=RuntimeError("boom SECRET-DETAIL")
    )
    body, headers = signed_request()
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://ai.test") as c:
        resp = await c.post(EXECUTE_URL, content=body, headers=headers)
    assert resp.status_code == 500
    assert resp.json() == {"detail": "Internal server error.", "code": "internal_error"}
    assert "SECRET-DETAIL" not in resp.text


@pytest.mark.integration
@pytest.mark.security
async def test_body_that_is_not_json_is_rejected_with_422(client):
    """B1: a correctly signed body that is not JSON is a validation error."""
    body = b"not json"
    resp = await client.post(EXECUTE_URL, content=body, headers=sign_body(body))
    assert resp.status_code == 422
    assert resp.json()["code"] == "validation_error"


@pytest.mark.integration
async def test_json_body_that_is_not_an_object_is_rejected_with_422(client):
    """B2: valid JSON that is not an object (a list) fails the request schema."""
    body = b"[]"
    resp = await client.post(EXECUTE_URL, content=body, headers=sign_body(body))
    assert resp.status_code == 422
    assert resp.json()["code"] == "validation_error"


class _RenderingHandler(logging.Handler):
    """Renders each event at emit time, so the correlation id is read in context."""

    def __init__(self) -> None:
        super().__init__(level=logging.INFO)
        self.records: list[logging.LogRecord] = []
        self.rendered: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(record)
        self.rendered.append(JsonFormatter().format(record))


@contextmanager
def _capture_execution_logs():
    handler = _RenderingHandler()
    logger = logging.getLogger("ai.execution")
    previous_level = logger.level
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    try:
        yield handler
    finally:
        logger.removeHandler(handler)
        logger.setLevel(previous_level)


@pytest.mark.integration
async def test_one_execution_event_is_logged_per_call(client):
    """H1: each execution emits one agent_execution event matching the response."""
    body, headers = signed_request()
    with _capture_execution_logs() as log:
        resp = await client.post(EXECUTE_URL, content=body, headers=headers)
    events = [r for r in log.records if r.getMessage() == "agent_execution"]
    assert len(events) == 1
    assert (
        events[0].extra_fields["execution_id"] == resp.json()["history"]["execution_id"]
    )


@pytest.mark.integration
async def test_logged_event_carries_the_signed_correlation_id(client):
    """H2: the rendered event's correlation_id is the signed correlation id."""
    body, headers = signed_request()
    with _capture_execution_logs() as log:
        await client.post(EXECUTE_URL, content=body, headers=headers)
    index = next(
        i for i, r in enumerate(log.records) if r.getMessage() == "agent_execution"
    )
    rendered = json.loads(log.rendered[index])
    assert rendered["correlation_id"] == valid_context()["context"]["correlation_id"]


@pytest.mark.integration
@pytest.mark.security
async def test_logs_contain_no_customer_message_or_answer(client, app):
    """H3: no rendered log line carries the customer's message or the answer text."""
    app.dependency_overrides[get_llm_provider] = lambda: FakeProvider(
        reply="Answer text here."
    )
    body, headers = signed_request()
    with _capture_execution_logs() as log:
        await client.post(EXECUTE_URL, content=body, headers=headers)
    combined = "\n".join(log.rendered)
    assert "Where is my order" not in combined
    assert "Answer text here" not in combined


@pytest.mark.integration
@pytest.mark.security
async def test_non_ascii_signature_header_is_rejected_with_401(client):
    """N2: a non-ASCII signature header returns 401, never a 500."""
    body, headers = signed_request()
    headers["X-SharpPace-Signature"] = ("é" * 64).encode("utf-8")
    resp = await client.post(EXECUTE_URL, content=body, headers=headers)
    assert resp.status_code == 401


@pytest.mark.integration
@pytest.mark.security
@pytest.mark.parametrize(
    "missing",
    ["X-SharpPace-Signature", "X-SharpPace-Timestamp", "X-SharpPace-Nonce"],
)
async def test_missing_auth_header_is_rejected_with_401(client, missing):
    """N3/N4: each required auth header, when absent, returns 401."""
    body, headers = signed_request()
    del headers[missing]
    resp = await client.post(EXECUTE_URL, content=body, headers=headers)
    assert resp.status_code == 401


@pytest.mark.integration
@pytest.mark.security
async def test_non_numeric_timestamp_header_is_rejected_with_401(client):
    """N5: a non-numeric timestamp header returns 401, not a parse 500."""
    body, headers = signed_request()
    headers["X-SharpPace-Timestamp"] = "not-a-number"
    resp = await client.post(EXECUTE_URL, content=body, headers=headers)
    assert resp.status_code == 401


@pytest.mark.integration
@pytest.mark.security
async def test_signature_bound_to_other_method_is_rejected_with_401(client):
    """N10: a request signed for GET but sent as POST returns 401."""
    body, headers = signed_request(method="GET")
    resp = await client.post(EXECUTE_URL, content=body, headers=headers)
    assert resp.status_code == 401


@pytest.mark.integration
@pytest.mark.security
async def test_signature_bound_to_other_path_is_rejected_with_401(client):
    """N11: a request signed for another path returns 401 on the execute route."""
    body, headers = signed_request(path="/api/v1/other")
    resp = await client.post(EXECUTE_URL, content=body, headers=headers)
    assert resp.status_code == 401


@pytest.mark.integration
async def test_uppercase_hex_signature_is_accepted(client):
    """N12: signature hex is case-normalised; an uppercase valid signature passes."""
    body, headers = signed_request()
    headers["X-SharpPace-Signature"] = headers["X-SharpPace-Signature"].upper()
    resp = await client.post(EXECUTE_URL, content=body, headers=headers)
    assert resp.status_code == 200, resp.text
