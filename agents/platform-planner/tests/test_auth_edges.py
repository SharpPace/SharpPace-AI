"""Task 8.02 - hop-1 authentication edge cases and registry/budget guards."""

from __future__ import annotations

import json

import httpx
import pytest
from agent_contracts.replay import NonceStoreUnavailableError
from agent_contracts.signing import KEY_ID_HEADER, TIMESTAMP_HEADER

from src.main import create_app
from src.modules.agent_registry.registry import AgentEntry, AgentRegistry
from src.modules.orchestration.budget import delegated, new_budget
from tests.conftest import (
    ORCHESTRATE_PATH,
    hop_headers,
    make_settings,
    orchestrate_payload,
)


class BrokenNonceStore:
    def check_and_record(self, nonce, *, now, ttl_seconds):
        raise NonceStoreUnavailableError("down")


def _client(**kwargs) -> httpx.AsyncClient:
    app = create_app(make_settings(), **kwargs)
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://planner"
    )


@pytest.mark.unit
async def test_unreachable_nonce_store_fails_closed_with_503():
    """If replay protection cannot be checked, the request is rejected, never accepted."""
    body = json.dumps(orchestrate_payload()).encode()
    response = await _client(nonce_store=BrokenNonceStore()).post(
        ORCHESTRATE_PATH, content=body, headers=hop_headers(body)
    )
    assert response.status_code == 503
    assert response.json()["code"] == "service_unavailable"


@pytest.mark.unit
async def test_non_numeric_timestamp_is_401():
    body = b"{}"
    headers = hop_headers(body)
    headers[TIMESTAMP_HEADER] = "yesterday"
    response = await _client().post(ORCHESTRATE_PATH, content=body, headers=headers)
    assert response.status_code == 401


@pytest.mark.unit
async def test_missing_key_id_header_is_401():
    body = b"{}"
    headers = hop_headers(body)
    del headers[KEY_ID_HEADER]
    response = await _client().post(ORCHESTRATE_PATH, content=body, headers=headers)
    assert response.status_code == 401


@pytest.mark.unit
async def test_declared_oversized_body_is_rejected_before_signature_work():
    body = b"x" * 200_000
    response = await _client().post(
        ORCHESTRATE_PATH, content=body, headers=hop_headers(body)
    )
    assert response.status_code == 413


@pytest.mark.unit
def test_duplicate_agent_ids_are_refused_by_the_registry():
    entry = AgentEntry("customer-support-agent", "http://a", True, frozenset())
    with pytest.raises(ValueError):
        AgentRegistry([entry, entry])


@pytest.mark.unit
def test_registry_get_returns_disabled_entries_but_available_does_not():
    entry = AgentEntry("customer-support-agent", "http://a", False, frozenset())
    registry = AgentRegistry([entry])
    assert registry.get("customer-support-agent") is entry
    assert registry.available("customer-support-agent") is None
    assert registry.get("unknown-agent") is None


@pytest.mark.unit
def test_delegated_budget_never_goes_below_zero_depth():
    child = delegated(new_budget(make_settings(), now_ms=1))
    assert child.max_delegation_depth == 0
    with pytest.raises(ValueError):
        delegated(child)


@pytest.mark.unit
def test_planner_key_id_can_be_chosen_explicitly_for_rotation():
    settings = make_settings(
        planner_to_agent_keys={
            "old": "old-hop2-key-0123456789abcdef-0123456789",
            "new": "new-hop2-key-0123456789abcdef-0123456789",
        },
        planner_to_agent_signing_key_id="new",
    )
    app = create_app(settings)
    assert app.state.invoker._key_id == "new"


@pytest.mark.unit
def test_unspecified_signing_key_id_defaults_deterministically():
    settings = make_settings(
        planner_to_agent_keys={
            "b": "bbbb-hop2-key-0123456789abcdef-0123456789",
            "a": "aaaa-hop2-key-0123456789abcdef-0123456789",
        }
    )
    assert create_app(settings).state.invoker._key_id == "a"
