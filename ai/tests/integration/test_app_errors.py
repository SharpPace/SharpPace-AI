"""Task 6.08 gap E — global error handlers return the project error shape."""

from __future__ import annotations

import httpx
import pytest

from tests.conftest import EXECUTE_PATH


@pytest.mark.integration
async def test_unknown_path_returns_project_error_shape(client):
    """E1: 404 for an unknown path uses {detail, code}."""
    resp = await client.get("/no-such-path")
    assert resp.status_code == 404
    assert resp.json() == {"detail": "Not Found", "code": "http_error"}


@pytest.mark.integration
async def test_wrong_method_returns_project_error_shape(client):
    """E2: 405 for a wrong method uses {detail, code}."""
    resp = await client.get(EXECUTE_PATH)
    assert resp.status_code == 405
    assert resp.json()["code"] == "http_error"


@pytest.mark.integration
async def test_request_validation_error_uses_project_shape(app):
    """E3: a typed path parameter that fails validation returns 422 in project shape.

    No production route takes a typed parameter, so a test-only route is added to
    this app object. Production code is unchanged.
    """

    async def _echo_int(n: int) -> dict:
        return {"n": n}

    app.add_api_route("/__test/int/{n}", _echo_int, methods=["GET"])
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://ai.test") as c:
        resp = await c.get("/__test/int/not-a-number")
    assert resp.status_code == 422
    assert resp.json() == {
        "detail": "Invalid request payload.",
        "code": "validation_error",
    }
