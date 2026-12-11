"""Task 8.04 - GET /api/v1/agent/descriptor (hop 2, signed by the planner).

RED phase: the route does not exist yet.
"""

from __future__ import annotations

import time

import pytest
from agent_contracts.v1 import AgentDescriptor

from tests.conftest import FakeProvider
from tests.hop2 import (
    DESCRIPTOR_PATH,
    HOP2_KEY,
    INVOKE_PATH,
    SUPPORT_CAPABILITIES,
    build_app,
    client_for,
    describe,
    hop2_headers,
    make_settings,
)


def make_client(**settings_over):
    return client_for(build_app(make_settings(**settings_over), FakeProvider()))


@pytest.mark.unit
async def test_descriptor_describes_the_support_agent():
    response = await describe(make_client())
    assert response.status_code == 200
    descriptor = AgentDescriptor.model_validate(response.json())
    assert descriptor.agent_id == "customer-support-agent"
    assert descriptor.contract_version == "1.0"
    assert descriptor.supported_contract_versions == ["1.0"]
    assert sorted(descriptor.declared_capabilities) == SUPPORT_CAPABILITIES


@pytest.mark.unit
@pytest.mark.security
async def test_descriptor_contains_no_secrets_prompts_or_urls():
    text = (await describe(make_client())).text
    for forbidden in (HOP2_KEY, "instructions", "http://", "https://", "base_url"):
        assert forbidden not in text


@pytest.mark.unit
@pytest.mark.security
async def test_descriptor_requires_a_valid_signature_with_a_uniform_401():
    client = make_client()
    unsigned = await client.get(DESCRIPTOR_PATH)
    wrong_key = await describe(client, key="wrong-key-0123456789abcdef0123456789")
    unknown_id = await describe(client, key_id="nope")
    assert (
        unsigned.status_code == wrong_key.status_code == unknown_id.status_code == 401
    )
    assert unsigned.json() == wrong_key.json() == unknown_id.json()


@pytest.mark.unit
@pytest.mark.security
async def test_descriptor_signature_is_bound_to_method_and_path():
    client = make_client()
    as_post = await client.get(
        DESCRIPTOR_PATH, headers=hop2_headers(b"", path=DESCRIPTOR_PATH, method="POST")
    )
    other_path = await client.get(
        DESCRIPTOR_PATH, headers=hop2_headers(b"", path=INVOKE_PATH, method="GET")
    )
    assert as_post.status_code == 401
    assert other_path.status_code == 401


@pytest.mark.unit
@pytest.mark.security
async def test_descriptor_replay_and_stale_timestamps_are_rejected():
    client = make_client()
    headers = hop2_headers(b"", path=DESCRIPTOR_PATH, method="GET", nonce="fixed-1")
    assert (await client.get(DESCRIPTOR_PATH, headers=headers)).status_code == 200
    assert (await client.get(DESCRIPTOR_PATH, headers=headers)).status_code == 401
    stale = await describe(client, ts=int(time.time()) - 300)
    assert stale.status_code == 401


@pytest.mark.unit
@pytest.mark.security
async def test_the_django_hop_token_cannot_authenticate_the_descriptor():
    """Hops are separate: a request signed with AI_INTERNAL_TOKEN is not the planner."""
    from tests.conftest import INTERNAL_TOKEN

    response = await describe(make_client(), key=INTERNAL_TOKEN, key_id="k1")
    assert response.status_code == 401


@pytest.mark.unit
@pytest.mark.security
async def test_unconfigured_hop2_keys_fail_closed():
    response = await describe(make_client(planner_to_agent_keys=None))
    assert response.status_code == 401


@pytest.mark.unit
async def test_rotation_accepts_either_active_key():
    keys = {
        "old": HOP2_KEY,
        "new": "planner-to-agent-key-b-0123456789abcdef",
    }
    client = make_client(planner_to_agent_keys=keys)
    assert (await describe(client, key=keys["old"], key_id="old")).status_code == 200
    assert (await describe(client, key=keys["new"], key_id="new")).status_code == 200
