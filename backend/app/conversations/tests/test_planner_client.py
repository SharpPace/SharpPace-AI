"""Task 9.02 — the Django to Platform Planner client, hop 1 (RED first).

One signed POST with the Phase 6 canonical string and an `X-Key-Id`. It refuses
redirects, bounds the response, and turns every transport problem into the single
`PlannerUnavailable` (no secrets, no raw response text in the message).
"""

import hashlib
import hmac
import io
import json
import urllib.error

import pytest
from django.test import override_settings

from conversations import planner_client
from conversations.planner_client import HttpPlannerClient, PlannerUnavailable

KEY = "planner-signing-key-0123456789abcdef"  # noqa: S105 - test fixture
SETTINGS = {
    "PLANNER_BASE_URL": "http://planner.internal:8010",
    "PLANNER_KEY_ID": "k1",
    "PLANNER_SIGNING_KEY": KEY,
    "PLANNER_TIMEOUT_S": 5,
}


class _Response:
    def __init__(self, body):
        self._body = body

    def read(self, limit=-1):
        return self._body if limit < 0 else self._body[:limit]

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class _Opener:
    def __init__(self, response=None, error=None):
        self.response, self.error, self.requests = response, error, []

    def open(self, request, timeout=None):
        self.requests.append((request, timeout))
        if self.error:
            raise self.error
        return self.response


def _client(monkeypatch, response=None, error=None):
    opener = _Opener(response, error)
    monkeypatch.setattr(planner_client, "_OPENER", opener)
    return HttpPlannerClient(), opener


@pytest.fixture(autouse=True)
def _planner_settings():
    with override_settings(**SETTINGS):
        yield


def test_posts_a_signed_request_and_returns_the_json(monkeypatch):
    client, opener = _client(monkeypatch, _Response(b'{"ok": true}'))
    assert client.orchestrate({"message": "hi"}) == {"ok": True}
    request, timeout = opener.requests[0]
    assert request.get_method() == "POST"
    assert request.full_url == "http://planner.internal:8010/api/v1/orchestrate"
    assert timeout == 5
    headers = {k.lower(): v for k, v in request.header_items()}
    body = request.data
    assert json.loads(body) == {"message": "hi"}
    canonical = (
        f"POST./api/v1/orchestrate.{headers['x-sharppace-timestamp']}."
        f"{headers['x-sharppace-nonce']}.{hashlib.sha256(body).hexdigest()}"
    ).encode()
    expected = hmac.new(KEY.encode(), canonical, hashlib.sha256).hexdigest()
    assert headers["x-sharppace-signature"] == expected
    assert headers["x-key-id"] == "k1"
    assert headers["content-type"] == "application/json"


def test_every_request_has_a_fresh_nonce(monkeypatch):
    client, opener = _client(monkeypatch, _Response(b"{}"))
    client.orchestrate({})
    client.orchestrate({})
    nonces = {dict(r.header_items())["X-sharppace-nonce"] for r, _ in opener.requests}
    assert len(nonces) == 2


@pytest.mark.parametrize("missing", ["PLANNER_BASE_URL", "PLANNER_KEY_ID", "PLANNER_SIGNING_KEY"])
def test_missing_configuration_is_unavailable_not_a_crash(monkeypatch, missing):
    client, opener = _client(monkeypatch, _Response(b"{}"))
    with override_settings(**{missing: ""}), pytest.raises(PlannerUnavailable):
        client.orchestrate({})
    assert opener.requests == []


def test_a_short_signing_key_is_refused(monkeypatch):
    client, opener = _client(monkeypatch, _Response(b"{}"))
    with override_settings(PLANNER_SIGNING_KEY="short"), pytest.raises(PlannerUnavailable):
        client.orchestrate({})
    assert opener.requests == []


def test_a_non_http_url_is_refused(monkeypatch):
    client, opener = _client(monkeypatch, _Response(b"{}"))
    with (
        override_settings(PLANNER_BASE_URL="file:///etc/passwd"),
        pytest.raises(PlannerUnavailable),
    ):
        client.orchestrate({})
    assert opener.requests == []


@pytest.mark.parametrize(
    "error",
    [
        urllib.error.URLError("refused"),
        urllib.error.HTTPError("http://x", 503, "unavailable", {}, io.BytesIO(b"secret detail")),
        TimeoutError(),
        OSError("reset"),
    ],
)
def test_transport_errors_become_planner_unavailable_without_details(monkeypatch, error):
    client, _ = _client(monkeypatch, error=error)
    with pytest.raises(PlannerUnavailable) as raised:
        client.orchestrate({})
    assert "secret detail" not in str(raised.value)


@pytest.mark.parametrize("body", [b"not json", b"[1, 2]", b'"text"', b""])
def test_a_non_object_answer_is_unavailable(monkeypatch, body):
    client, _ = _client(monkeypatch, _Response(body))
    with pytest.raises(PlannerUnavailable):
        client.orchestrate({})


def test_an_oversized_answer_is_unavailable(monkeypatch):
    client, _ = _client(monkeypatch, _Response(b" " * (planner_client.MAX_RESPONSE_BYTES + 10)))
    with pytest.raises(PlannerUnavailable):
        client.orchestrate({})


def test_redirects_are_not_followed():
    handler = planner_client._NoRedirect()
    assert handler.redirect_request(None, None, 302, "Found", {}, "http://evil/") is None


def test_the_default_client_is_configurable_by_dotted_path():
    with override_settings(PLANNER_CLIENT="conversations.planner_client.HttpPlannerClient"):
        assert isinstance(planner_client.get_planner_client(), HttpPlannerClient)
