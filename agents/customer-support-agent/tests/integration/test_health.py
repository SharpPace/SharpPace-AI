"""Task 6.01 — health and readiness endpoints (unauthenticated, no provider calls)."""

from __future__ import annotations

import pytest


@pytest.mark.integration
async def test_health_live_returns_ok(client):
    """Liveness probe is public and returns 200 without authentication."""
    resp = await client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


@pytest.mark.integration
async def test_health_ready_returns_ok(client):
    """Readiness probe reports ready when configuration is present."""
    resp = await client.get("/health/ready")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] in {"ok", "ready"}


@pytest.mark.integration
async def test_readiness_is_503_when_configuration_is_missing(client, app, settings):
    """R1: an empty Bedrock region makes the service report not ready."""
    app.state.settings = settings.model_copy(update={"bedrock_region": ""})
    resp = await client.get("/health/ready")
    assert resp.status_code == 503
    assert resp.json() == {"status": "not_ready"}
