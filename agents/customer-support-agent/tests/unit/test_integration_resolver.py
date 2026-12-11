"""Task 8.09 - signed Django integration lookup client and resolver (RED).

Driven through httpx.MockTransport: no network, no Django process.
"""

from __future__ import annotations

import json
import uuid

import httpx
import pytest

from src.modules.knowledge.ingestion.django_client import (
    DjangoInternalClient,
    sign_request,
)
from src.modules.tools.exceptions import IntegrationLookupError
from src.modules.tools.integrations import DjangoIntegrationResolver, IntegrationBinding

TOKEN = "resolver-token-0123456789abcdef"  # noqa: S105 - test fixture
ORG = uuid.uuid4()
CONNECTION = uuid.uuid4()


def _body(**over):
    values = {
        "organisation_id": str(ORG),
        "integration_type": "fake_store",
        "available": True,
        "status": "connected",
        "connection_id": str(CONNECTION),
        "config": {"store_url": "https://shop.example.com"},
        "credential_version": 1,
    }
    values.update(over)
    return values


def _client(handler, requests=None):
    def wrapped(request):
        if requests is not None:
            requests.append(request)
        return handler(request)

    http = httpx.AsyncClient(
        transport=httpx.MockTransport(wrapped), follow_redirects=False
    )
    return DjangoInternalClient(base_url="http://django:8000", token=TOKEN, http=http)


def _resolver(handler, requests=None):
    return DjangoIntegrationResolver(client_factory=lambda: _client(handler, requests))


def _ok(**over):
    return lambda _request: httpx.Response(200, json=_body(**over))


@pytest.mark.unit
async def test_resolve_returns_a_typed_binding():
    binding = await _resolver(_ok()).resolve(ORG, "fake_store")
    assert isinstance(binding, IntegrationBinding)
    assert binding.organisation_id == ORG
    assert binding.available is True
    assert binding.connection_id == CONNECTION
    assert binding.config == {"store_url": "https://shop.example.com"}


@pytest.mark.unit
async def test_unavailable_answer_is_returned_not_raised():
    body = {
        "organisation_id": str(ORG),
        "integration_type": "fake_store",
        "available": False,
        "status": "none",
    }
    resolver = _resolver(lambda _r: httpx.Response(200, json=body))
    binding = await resolver.resolve(ORG, "fake_store")
    assert binding.available is False
    assert binding.connection_id is None
    assert binding.config == {}


@pytest.mark.unit
async def test_request_is_a_signed_get_without_a_body_or_query():
    seen: list[httpx.Request] = []
    await _resolver(_ok(), seen).resolve(ORG, "fake_store")
    (request,) = seen
    path = f"/api/v1/integrations/internal/organisations/{ORG}/resolve/fake_store/"
    assert request.method == "GET"
    assert request.url.path == path
    assert request.url.query == b""
    assert request.content == b""
    expected = sign_request(
        token=TOKEN,
        method="GET",
        path=path,
        timestamp=int(request.headers["X-SharpPace-Timestamp"]),
        nonce=request.headers["X-SharpPace-Nonce"],
        body=b"",
    )
    assert request.headers["X-SharpPace-Signature"] == expected
    assert TOKEN not in json.dumps(dict(request.headers))


@pytest.mark.unit
async def test_every_call_uses_a_fresh_nonce():
    seen: list[httpx.Request] = []
    resolver = _resolver(_ok(), seen)
    await resolver.resolve(ORG, "fake_store")
    await resolver.resolve(ORG, "fake_store")
    assert seen[0].headers["X-SharpPace-Nonce"] != seen[1].headers["X-SharpPace-Nonce"]


@pytest.mark.unit
@pytest.mark.parametrize(
    "integration_type", ["Shop", "../x", "a b", "", "x" * 41, "1shop"]
)
async def test_malformed_type_is_refused_before_any_request(integration_type):
    seen: list[httpx.Request] = []
    with pytest.raises(IntegrationLookupError):
        await _resolver(_ok(), seen).resolve(ORG, integration_type)
    assert seen == []


@pytest.mark.unit
@pytest.mark.parametrize("status_code", [400, 403, 404, 429, 500, 502, 503])
async def test_error_statuses_fail_closed_with_a_single_attempt(status_code):
    seen: list[httpx.Request] = []
    resolver = _resolver(lambda _r: httpx.Response(status_code), seen)
    with pytest.raises(IntegrationLookupError):
        await resolver.resolve(ORG, "fake_store")
    assert len(seen) == 1


@pytest.mark.unit
async def test_transport_failure_fails_closed_with_a_single_attempt():
    seen: list[httpx.Request] = []

    def boom(_request):
        raise httpx.ConnectError("refused")

    with pytest.raises(IntegrationLookupError):
        await _resolver(boom, seen).resolve(ORG, "fake_store")
    assert len(seen) == 1


@pytest.mark.unit
@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, content=b"not json"),
        httpx.Response(200, json=["a"]),
        httpx.Response(200, json={}),
        httpx.Response(200, json=_body(status="mystery")),
        httpx.Response(200, json=_body(organisation_id="not-a-uuid")),
        httpx.Response(200, json=_body(config="string")),
        httpx.Response(302, headers={"Location": "http://evil.example/"}),
    ],
)
async def test_malformed_or_redirecting_answers_fail_closed(response):
    with pytest.raises(IntegrationLookupError):
        await _resolver(lambda _r: response).resolve(ORG, "fake_store")


@pytest.mark.unit
async def test_redirects_are_never_followed():
    seen: list[httpx.Request] = []

    def redirect(request):
        if request.url.host == "evil.example":
            return httpx.Response(200, json=_body())
        return httpx.Response(302, headers={"Location": "http://evil.example/steal"})

    with pytest.raises(IntegrationLookupError):
        await _resolver(redirect, seen).resolve(ORG, "fake_store")
    assert [r.url.host for r in seen] == ["django"]


@pytest.mark.unit
async def test_oversized_answers_fail_closed():
    huge = _body(config={"k": "x" * 40_000})
    resolver = _resolver(lambda _r: httpx.Response(200, json=huge))
    with pytest.raises(IntegrationLookupError):
        await resolver.resolve(ORG, "fake_store")


@pytest.mark.unit
async def test_lookup_error_messages_hold_no_ids_or_urls():
    with pytest.raises(IntegrationLookupError) as caught:
        await _resolver(lambda _r: httpx.Response(500)).resolve(ORG, "fake_store")
    text = str(caught.value)
    assert str(ORG) not in text
    assert "django" not in text
    assert TOKEN not in text


@pytest.mark.unit
async def test_client_is_closed_after_each_lookup():
    closed = []

    def factory():
        client = _client(_ok())
        original = client._http.aclose

        async def tracking():
            closed.append(True)
            await original()

        client._http.aclose = tracking  # type: ignore[method-assign]
        return client

    await DjangoIntegrationResolver(client_factory=factory).resolve(ORG, "fake_store")
    assert closed == [True]


@pytest.mark.unit
async def test_default_factory_builds_the_client_from_settings(monkeypatch):
    created = []

    class Spy:
        @classmethod
        def from_settings(cls):
            created.append(True)
            return _client(_ok())

    monkeypatch.setattr("src.modules.tools.integrations.DjangoInternalClient", Spy)
    await DjangoIntegrationResolver().resolve(ORG, "fake_store")
    assert created == [True]
