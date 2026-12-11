"""Task 8.03 - the catalogue endpoints (hop-1 signed, GET and POST).

RED phase: ``GET /api/v1/agents`` and ``POST /api/v1/agents/probe`` do not exist yet.
"""

from __future__ import annotations

import time

import httpx
import pytest
from agent_contracts.v1 import CatalogueResponse

from src.main import create_app
from tests.conftest import (
    HOP1_KEY,
    HOP2_KEY,
    SUPPORT,
    AgentStub,
    hop_headers,
    make_settings,
)

AGENTS_PATH = "/api/v1/agents"
PROBE_PATH = "/api/v1/agents/probe"


def app_client(settings=None, handler=None):
    stub = AgentStub(handler=handler)
    app = create_app(
        settings or make_settings(), agent_transport=httpx.MockTransport(stub)
    )
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://planner"
    ), stub


async def get_agents(client, **hdr):
    return await client.get(
        AGENTS_PATH, headers=hop_headers(b"", path=AGENTS_PATH, method="GET", **hdr)
    )


async def post_probe(client, **hdr):
    return await client.post(
        PROBE_PATH, content=b"", headers=hop_headers(b"", path=PROBE_PATH, **hdr)
    )


@pytest.mark.unit
async def test_catalogue_lists_configured_agents():
    client, _ = app_client()
    response = await get_agents(client)
    assert response.status_code == 200
    parsed = CatalogueResponse.model_validate(response.json())
    assert [a.agent_id for a in parsed.agents] == [SUPPORT]
    assert parsed.agents[0].state == "unknown"
    assert parsed.agents[0].enabled is True


@pytest.mark.unit
async def test_catalogue_never_exposes_urls_or_secrets():
    client, _ = app_client()
    text = (await get_agents(client)).text
    for forbidden in (
        "customer-support-agent:8000",
        "http://",
        HOP1_KEY,
        HOP2_KEY,
        "base_url",
    ):
        assert forbidden not in text


@pytest.mark.unit
async def test_disabled_agent_is_reported_disabled():
    client, _ = app_client(make_settings(customer_support_agent_enabled=False))
    entry = (await get_agents(client)).json()["agents"][0]
    assert entry["state"] == "disabled"
    assert entry["enabled"] is False


@pytest.mark.unit
async def test_catalogue_requires_a_valid_signature():
    client, _ = app_client()
    unsigned = await client.get(AGENTS_PATH)
    assert unsigned.status_code == 401
    bad = await get_agents(client, key="wrong-key-0123456789abcdef0123456789")
    assert bad.status_code == 401
    assert bad.json() == unsigned.json()


@pytest.mark.unit
async def test_signature_is_bound_to_the_method_and_the_path():
    client, _ = app_client()
    # A GET signed as POST must not verify.
    wrong_method = await client.get(
        AGENTS_PATH, headers=hop_headers(b"", path=AGENTS_PATH, method="POST")
    )
    assert wrong_method.status_code == 401
    # A signature for another path must not verify.
    other_path = await client.get(
        AGENTS_PATH, headers=hop_headers(b"", path="/api/v1/orchestrate", method="GET")
    )
    assert other_path.status_code == 401
    # The probe signature cannot be replayed against the read endpoint.
    probe_sig = await client.get(
        AGENTS_PATH, headers=hop_headers(b"", path=PROBE_PATH, method="GET")
    )
    assert probe_sig.status_code == 401


@pytest.mark.unit
async def test_catalogue_signature_replay_is_rejected():
    client, _ = app_client()
    headers = hop_headers(b"", path=AGENTS_PATH, method="GET", nonce="fixed-nonce-1")
    assert (await client.get(AGENTS_PATH, headers=headers)).status_code == 200
    assert (await client.get(AGENTS_PATH, headers=headers)).status_code == 401


@pytest.mark.unit
async def test_stale_timestamps_are_rejected():
    client, _ = app_client()
    response = await get_agents(client, ts=int(time.time()) - 120)
    assert response.status_code == 401


@pytest.mark.unit
async def test_a_get_with_a_body_is_refused_or_must_match_the_signature():
    client, _ = app_client()
    headers = hop_headers(b"", path=AGENTS_PATH, method="GET")
    response = await client.request(
        "GET", AGENTS_PATH, content=b'{"x":1}', headers=headers
    )
    assert response.status_code in {400, 401, 413, 422}


@pytest.mark.unit
async def test_probe_updates_the_catalogue_and_returns_it():
    from tests.test_agent_probe import descriptor

    def handler(request, body):
        return httpx.Response(200, json=descriptor())

    stub = AgentStub()

    def transport(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/agent/descriptor":
            return httpx.Response(200, json=descriptor())
        return stub(request)

    app = create_app(make_settings(), agent_transport=httpx.MockTransport(transport))
    client = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://planner"
    )
    probed = await post_probe(client)
    assert probed.status_code == 200
    assert probed.json()["agents"][0]["state"] == "healthy"
    listed = (await get_agents(client)).json()
    assert listed["agents"][0]["state"] == "healthy"
    assert listed["agents"][0]["last_checked_epoch_ms"] is not None


@pytest.mark.unit
async def test_probe_requires_a_valid_signature_and_rejects_get():
    client, _ = app_client()
    assert (await client.post(PROBE_PATH, content=b"")).status_code == 401
    got = await client.get(
        PROBE_PATH, headers=hop_headers(b"", path=PROBE_PATH, method="GET")
    )
    assert got.status_code == 405


@pytest.mark.unit
async def test_probe_failure_of_an_agent_still_returns_200_with_the_state():
    def transport(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down")

    app = create_app(make_settings(), agent_transport=httpx.MockTransport(transport))
    client = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://planner"
    )
    response = await post_probe(client)
    assert response.status_code == 200
    assert response.json()["agents"][0]["last_error_code"] == "agent_unavailable"


@pytest.mark.unit
async def test_catalogue_response_is_contract_version_one():
    client, _ = app_client()
    assert (await get_agents(client)).json()["contract_version"] == "1.0"
