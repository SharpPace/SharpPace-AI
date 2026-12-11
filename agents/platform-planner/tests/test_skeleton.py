"""Task 8.01 - platform-planner skeleton: app factory, settings, health, hop-1 authentication.

RED phase: ``agents/platform-planner/src`` does not exist yet, so these fail at import.
Scope is deliberately the skeleton only. Routing, attenuation, budgets and the platform
response guard are Task 8.02.
"""

from __future__ import annotations

import json
import time
import uuid

import httpx
import pytest
from agent_contracts.signing import (
    KEY_ID_HEADER,
    NONCE_HEADER,
    SIGNATURE_HEADER,
    TIMESTAMP_HEADER,
    sign_request,
)
from pydantic import ValidationError

from src.infrastructure.config import Settings
from src.main import create_app

HOP1_KEY = "django-to-planner-key-0123456789abcdef"
HOP2_KEY = "planner-to-agent-key-0123456789abcdef"
ORCHESTRATE_PATH = "/api/v1/orchestrate"


def make_settings(**over) -> Settings:
    values = dict(
        django_to_planner_keys={"k1": HOP1_KEY},
        planner_to_agent_keys={"k1": HOP2_KEY},
        customer_support_agent_url="http://customer-support-agent:8000",
    )
    values.update(over)
    return Settings(**values)


@pytest.fixture
def client():
    app = create_app(make_settings())
    transport = httpx.ASGITransport(app=app)
    return httpx.AsyncClient(transport=transport, base_url="http://planner")


def signed_headers(
    body: bytes, *, key: str = HOP1_KEY, key_id: str = "k1", nonce=None, ts=None
):
    ts = int(time.time()) if ts is None else ts
    nonce = nonce or uuid.uuid4().hex
    signature = sign_request(
        secret=key,
        method="POST",
        path=ORCHESTRATE_PATH,
        timestamp=ts,
        nonce=nonce,
        body=body,
    )
    return {
        KEY_ID_HEADER: key_id,
        TIMESTAMP_HEADER: str(ts),
        NONCE_HEADER: nonce,
        SIGNATURE_HEADER: signature,
        "content-type": "application/json",
    }


@pytest.mark.unit
def test_settings_accept_valid_keys():
    settings = make_settings()
    assert set(settings.django_to_planner_keys) == {"k1"}


@pytest.mark.unit
@pytest.mark.parametrize("field", ["django_to_planner_keys", "planner_to_agent_keys"])
def test_weak_or_missing_keys_are_refused_at_start_up(field):
    with pytest.raises(ValidationError):
        make_settings(**{field: {"k1": "short"}})
    with pytest.raises(ValidationError):
        make_settings(**{field: {}})


@pytest.mark.unit
def test_each_hop_must_use_a_different_secret():
    """One leaked hop key must not authenticate the other hop."""
    with pytest.raises(ValidationError):
        make_settings(planner_to_agent_keys={"k1": HOP1_KEY})


@pytest.mark.unit
def test_planner_is_stateless_and_has_no_database_settings():
    settings = make_settings()
    for name in ("database_url", "db_url", "postgres_dsn", "sqlalchemy_url"):
        assert not hasattr(settings, name)


@pytest.mark.unit
async def test_health_is_public_and_reports_the_service(client):
    response = await client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["service"] == "platform-planner"


@pytest.mark.unit
async def test_orchestrate_requires_authentication(client):
    response = await client.post(ORCHESTRATE_PATH, content=b"{}")
    assert response.status_code == 401


@pytest.mark.unit
async def test_orchestrate_rejects_a_forged_signature(client):
    body = json.dumps({"message": "hi"}).encode()
    headers = signed_headers(body, key="forged-key-0123456789abcdef-0123456789")
    response = await client.post(ORCHESTRATE_PATH, content=body, headers=headers)
    assert response.status_code == 401


@pytest.mark.unit
async def test_orchestrate_rejects_the_other_hops_key(client):
    """A planner-to-agent key must not authenticate a Django-to-planner request."""
    body = json.dumps({"message": "hi"}).encode()
    response = await client.post(
        ORCHESTRATE_PATH, content=body, headers=signed_headers(body, key=HOP2_KEY)
    )
    assert response.status_code == 401


@pytest.mark.unit
async def test_orchestrate_rejects_an_unknown_key_id(client):
    body = b"{}"
    response = await client.post(
        ORCHESTRATE_PATH, content=body, headers=signed_headers(body, key_id="nope")
    )
    assert response.status_code == 401


@pytest.mark.unit
async def test_orchestrate_rejects_a_stale_timestamp(client):
    body = b"{}"
    response = await client.post(
        ORCHESTRATE_PATH,
        content=body,
        headers=signed_headers(body, ts=int(time.time()) - 3600),
    )
    assert response.status_code == 401


@pytest.mark.unit
async def test_orchestrate_rejects_a_replayed_nonce(client):
    """A correctly signed request passes authentication once; the same nonce again is rejected."""
    body = b"{}"
    headers = signed_headers(body, nonce="replay-me-0001")
    first = await client.post(ORCHESTRATE_PATH, content=body, headers=headers)
    second = await client.post(ORCHESTRATE_PATH, content=body, headers=headers)
    assert (
        first.status_code != 401
    )  # authenticated; the empty body then fails validation (422)
    assert second.status_code == 401


@pytest.mark.unit
async def test_unauthenticated_errors_do_not_reveal_why(client):
    forged = await client.post(
        ORCHESTRATE_PATH, content=b"{}", headers=signed_headers(b"{}", key="x" * 40)
    )
    missing = await client.post(ORCHESTRATE_PATH, content=b"{}")
    assert forged.json() == missing.json()
