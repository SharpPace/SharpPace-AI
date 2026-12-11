"""Task 8.02 - the hop-2 invoker: signed call to a specialist agent, safe failure mapping.

RED phase: ``src.modules.orchestration.invoker`` does not exist yet.
"""

from __future__ import annotations

import json
import uuid

import httpx
import pytest
from agent_contracts.signing import (
    KEY_ID_HEADER,
    NONCE_HEADER,
    SIGNATURE_HEADER,
    TIMESTAMP_HEADER,
    verify_request,
)
from agent_contracts.v1 import AgentRequest, AgentResponse

from src.modules.agent_registry.registry import AgentEntry
from src.modules.orchestration.invoker import AgentInvocationError, AgentInvoker
from tests.conftest import (
    AGENT_INVOKE_PATH,
    HOP1_KEY,
    HOP2_KEY,
    SUPPORT,
    AgentStub,
    agent_response_json,
    context_data,
)

ENTRY = AgentEntry(
    agent_id=SUPPORT,
    base_url="http://customer-support-agent:8000",
    enabled=True,
    declared_capabilities=frozenset({"knowledge.view"}),
)
NOW_MS = 1_760_000_000_000


def agent_request(**over) -> AgentRequest:
    data = {
        "contract_version": "1.0",
        "execution_id": str(uuid.uuid4()),
        "root_execution_id": str(uuid.uuid4()),
        "parent_execution_id": None,
        "correlation_id": "corr-1",
        "agent_id": SUPPORT,
        "context": context_data(allowed_capabilities=["knowledge.view"]),
        "budget": {
            "max_delegation_depth": 0,
            "remaining_llm_calls": 3,
            "remaining_tool_calls": 4,
            "max_tool_rounds": 2,
            "deadline_epoch_ms": NOW_MS + 15_000,
        },
        "message": "Hi",
        "task_payload": None,
    }
    data.update(over)
    return AgentRequest.model_validate(data)


def invoker(stub: AgentStub, **over) -> AgentInvoker:
    kwargs = dict(
        client=httpx.AsyncClient(transport=httpx.MockTransport(stub)),
        signing_keys={"k1": HOP2_KEY},
        signing_key_id="k1",
        max_response_bytes=262_144,
        clock_ms=lambda: NOW_MS,
        clock_seconds=lambda: NOW_MS // 1000,
    )
    kwargs.update(over)
    return AgentInvoker(**kwargs)


@pytest.mark.unit
async def test_sends_a_signed_post_to_the_agent_invoke_path():
    stub = AgentStub()
    request = agent_request()
    result = await invoker(stub).invoke(ENTRY, request)
    assert isinstance(result, AgentResponse)
    (sent,) = stub.requests
    assert sent.method == "POST"
    assert str(sent.url) == f"http://customer-support-agent:8000{AGENT_INVOKE_PATH}"
    assert json.loads(sent.content)["execution_id"] == str(request.execution_id)
    verify_request(
        keys={"k1": HOP2_KEY},
        key_id=sent.headers[KEY_ID_HEADER],
        method="POST",
        path=AGENT_INVOKE_PATH,
        timestamp=int(sent.headers[TIMESTAMP_HEADER]),
        nonce=sent.headers[NONCE_HEADER],
        body=sent.content,
        signature=sent.headers[SIGNATURE_HEADER],
        now=NOW_MS // 1000,
    )


@pytest.mark.unit
async def test_every_call_uses_a_fresh_nonce():
    stub = AgentStub()
    inv = invoker(stub)
    await inv.invoke(ENTRY, agent_request())
    await inv.invoke(ENTRY, agent_request())
    assert (
        stub.requests[0].headers[NONCE_HEADER] != stub.requests[1].headers[NONCE_HEADER]
    )


@pytest.mark.unit
async def test_the_hop_1_key_does_not_sign_hop_2():
    """Separate per-hop secrets: a hop-2 call must not verify under the hop-1 key."""
    from agent_contracts.signing import InvalidSignatureError

    stub = AgentStub()
    await invoker(stub).invoke(ENTRY, agent_request())
    (sent,) = stub.requests
    with pytest.raises(InvalidSignatureError):
        verify_request(
            keys={"k1": HOP1_KEY},
            key_id="k1",
            method="POST",
            path=AGENT_INVOKE_PATH,
            timestamp=int(sent.headers[TIMESTAMP_HEADER]),
            nonce=sent.headers[NONCE_HEADER],
            body=sent.content,
            signature=sent.headers[SIGNATURE_HEADER],
            now=NOW_MS // 1000,
        )


@pytest.mark.unit
async def test_no_ambient_credentials_are_forwarded():
    stub = AgentStub()
    await invoker(stub).invoke(ENTRY, agent_request())
    lowered = {k.lower() for k in stub.requests[0].headers}
    assert {"authorization", "cookie"}.isdisjoint(lowered)


@pytest.mark.unit
async def test_redirects_are_not_followed():
    stub = AgentStub(
        handler=lambda r, b: httpx.Response(302, headers={"location": "http://evil/"})
    )
    with pytest.raises(AgentInvocationError) as info:
        await invoker(stub).invoke(ENTRY, agent_request())
    assert info.value.code == "agent_error"
    assert len(stub.requests) == 1


@pytest.mark.unit
async def test_request_timeout_is_capped_by_the_remaining_deadline():
    stub = AgentStub()
    request = agent_request(
        budget={
            "max_delegation_depth": 0,
            "remaining_llm_calls": 3,
            "remaining_tool_calls": 4,
            "max_tool_rounds": 2,
            "deadline_epoch_ms": NOW_MS + 2_000,
        }
    )
    await invoker(stub).invoke(ENTRY, request)
    timeout = stub.requests[0].extensions["timeout"]
    assert 0 < timeout["read"] <= 2.0


@pytest.mark.unit
async def test_deadline_already_passed_never_calls_the_agent():
    stub = AgentStub()
    request = agent_request(
        budget={
            "max_delegation_depth": 0,
            "remaining_llm_calls": 3,
            "remaining_tool_calls": 4,
            "max_tool_rounds": 2,
            "deadline_epoch_ms": NOW_MS - 1,
        }
    )
    with pytest.raises(AgentInvocationError) as info:
        await invoker(stub).invoke(ENTRY, request)
    assert info.value.code == "deadline_exceeded"
    assert stub.requests == []


@pytest.mark.unit
@pytest.mark.parametrize(
    "exception,code",
    [
        (httpx.ReadTimeout("slow"), "agent_timeout"),
        (httpx.ConnectTimeout("slow"), "agent_timeout"),
        (httpx.ConnectError("refused"), "agent_unavailable"),
        (httpx.RemoteProtocolError("bad"), "agent_unavailable"),
    ],
)
async def test_transport_failures_map_to_fixed_codes(exception, code):
    def boom(request, body):
        raise exception

    with pytest.raises(AgentInvocationError) as info:
        await invoker(AgentStub(handler=boom)).invoke(ENTRY, agent_request())
    assert info.value.code == code


@pytest.mark.unit
@pytest.mark.parametrize("status", [400, 401, 403, 404, 422, 429, 500, 502, 503])
async def test_non_200_responses_map_to_agent_error_without_leaking_the_body(status):
    stub = AgentStub(
        handler=lambda r, b: httpx.Response(status, text="SECRET-INTERNAL-DETAIL")
    )
    with pytest.raises(AgentInvocationError) as info:
        await invoker(stub).invoke(ENTRY, agent_request())
    assert info.value.code == "agent_error"
    assert "SECRET-INTERNAL-DETAIL" not in str(info.value)


@pytest.mark.unit
@pytest.mark.parametrize(
    "make_response",
    [
        lambda body: httpx.Response(200, text="not json"),
        lambda body: httpx.Response(200, json=["a", "list"]),
        lambda body: httpx.Response(200, json={"status": "completed"}),
        lambda body: httpx.Response(
            200, json={**agent_response_json(body), "debug_prompt": "x"}
        ),
        lambda body: httpx.Response(
            200, json={**agent_response_json(body), "contract_version": "2.0"}
        ),
        lambda body: httpx.Response(
            200, json={**agent_response_json(body), "agent_id": "other-agent"}
        ),
        lambda body: httpx.Response(
            200, json={**agent_response_json(body), "execution_id": str(uuid.uuid4())}
        ),
    ],
    ids=[
        "not-json",
        "list",
        "missing-fields",
        "extra-field",
        "wrong-version",
        "wrong-agent",
        "wrong-execution",
    ],
)
async def test_malformed_or_mismatched_responses_are_invalid(make_response):
    stub = AgentStub(handler=lambda r, b: make_response(b))
    with pytest.raises(AgentInvocationError) as info:
        await invoker(stub).invoke(ENTRY, agent_request())
    assert info.value.code == "agent_invalid_response"


@pytest.mark.unit
async def test_oversized_responses_are_rejected():
    stub = AgentStub(
        handler=lambda r, b: httpx.Response(
            200, json={**agent_response_json(b), "answer": "x" * 5000}
        )
    )
    with pytest.raises(AgentInvocationError) as info:
        await invoker(stub, max_response_bytes=1000).invoke(ENTRY, agent_request())
    assert info.value.code == "agent_invalid_response"


@pytest.mark.unit
async def test_unknown_signing_key_is_refused_at_construction():
    with pytest.raises(ValueError):
        invoker(AgentStub(), signing_key_id="missing")
