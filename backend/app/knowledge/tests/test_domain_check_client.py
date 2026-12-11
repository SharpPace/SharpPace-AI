"""Task 7.02b — Django client for the AI domain check (RED).

Written before the code exists (CLAUDE.md section 4, step 4). RED until the owner
incorporates docs/engineering/proposals/task-7.02b-domain-verification-proposal.md:
`knowledge.domain_check_client` and `knowledge.internal_auth.sign_request` do not
exist yet, so each test fails with ImportError (or AttributeError for the setting).

These tests need no database and no Redis. The HTTP opener is replaced by a fake,
so nothing leaves the process. They check the outbound request (route, method,
signature over the same canonical string the AI service verifies, timeout), the
refusal of redirects, the response size cap, strict parsing of the answer, and the
mapping of transport failures to DomainCheckUnavailable.
"""

import json
import urllib.error

import pytest
from django.test import override_settings

from knowledge.tests.helpers import INTERNAL_TOKEN

TOKEN = "Zk3vQ9pL7sWx2NmR8tYb4hJc6uAe1dFg"  # noqa: S105 - test-only fixture, 32 characters as issued
AI_BASE = "http://ai.test:8001"
CLIENT_OVERRIDES = override_settings(AI_INTERNAL_TOKEN=INTERNAL_TOKEN, AI_SERVICE_BASE_URL=AI_BASE)


class _FakeResponse:
    def __init__(self, body: bytes):
        self._body = body

    def read(self, size=-1):
        if size is None or size < 0:
            return self._body
        return self._body[:size]

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False


def _capture_open(monkeypatch, *, body=b'{"verified": true, "reason": "ok"}', error=None):
    """Replaces the client's opener. Returns the list that records each call."""
    from knowledge import domain_check_client as client

    sent: list[dict] = []

    def fake_open(request, timeout=None):
        sent.append({"request": request, "timeout": timeout})
        if error is not None:
            raise error
        return _FakeResponse(body)

    monkeypatch.setattr(client._OPENER, "open", fake_open)
    return sent


# --- outbound request -----------------------------------------------------------------


@CLIENT_OVERRIDES
def test_request_is_a_post_to_the_domain_check_route(monkeypatch):
    from knowledge import domain_check_client as client

    sent = _capture_open(monkeypatch)

    client.request_domain_check(domain="shop.example.com", token=TOKEN)

    request = sent[0]["request"]
    assert request.get_method() == "POST"
    assert request.full_url == AI_BASE + client.DOMAIN_CHECK_PATH


@CLIENT_OVERRIDES
def test_request_is_signed_with_the_shared_canonical_string(monkeypatch):
    from knowledge import domain_check_client as client
    from knowledge.internal_auth import sign_request

    sent = _capture_open(monkeypatch)

    client.request_domain_check(domain="shop.example.com", token=TOKEN)

    request = sent[0]["request"]
    headers = {name.lower(): value for name, value in request.headers.items()}
    body = request.data
    expected = sign_request(
        token=INTERNAL_TOKEN,
        method="POST",
        path=client.DOMAIN_CHECK_PATH,
        timestamp=int(headers["x-sharppace-timestamp"]),
        nonce=headers["x-sharppace-nonce"],
        body=body,
    )
    assert headers["x-sharppace-signature"] == expected
    assert json.loads(body) == {"domain": "shop.example.com", "token": TOKEN}


@CLIENT_OVERRIDES
def test_request_uses_the_configured_timeout(monkeypatch, settings):
    from knowledge import domain_check_client as client

    sent = _capture_open(monkeypatch)

    client.request_domain_check(domain="shop.example.com", token=TOKEN)

    assert sent[0]["timeout"] == settings.KNOWLEDGE_DOMAIN_CHECK_TIMEOUT_S


def test_domain_check_timeout_setting_has_its_default():
    from django.conf import settings

    assert settings.KNOWLEDGE_DOMAIN_CHECK_TIMEOUT_S == 15


# --- redirects ------------------------------------------------------------------------


def test_redirects_are_never_followed():
    from knowledge import domain_check_client as client

    handler = client._NoRedirect()

    followed = handler.redirect_request(
        None, None, 302, "Found", {}, "https://elsewhere.example.net/"
    )

    assert followed is None


# --- strict parsing of the answer -------------------------------------------------------


@CLIENT_OVERRIDES
def test_a_valid_answer_is_returned_as_a_result(monkeypatch):
    from knowledge import domain_check_client as client

    _capture_open(monkeypatch, body=b'{"verified": true, "reason": "ok"}')

    result = client.request_domain_check(domain="shop.example.com", token=TOKEN)

    assert result.verified is True
    assert result.reason == "ok"


@CLIENT_OVERRIDES
def test_an_answer_over_the_size_cap_is_unavailable(monkeypatch):
    from knowledge import domain_check_client as client

    _capture_open(monkeypatch, body=b'{"verified": false, "reason": "' + b"x" * 5000 + b'"}')

    with pytest.raises(client.DomainCheckUnavailable):
        client.request_domain_check(domain="shop.example.com", token=TOKEN)


@CLIENT_OVERRIDES
def test_an_answer_that_is_not_json_is_unavailable(monkeypatch):
    from knowledge import domain_check_client as client

    _capture_open(monkeypatch, body=b"<html>server error</html>")

    with pytest.raises(client.DomainCheckUnavailable):
        client.request_domain_check(domain="shop.example.com", token=TOKEN)


@CLIENT_OVERRIDES
def test_an_answer_with_a_non_boolean_verified_field_is_unavailable(monkeypatch):
    from knowledge import domain_check_client as client

    _capture_open(monkeypatch, body=b'{"verified": "yes", "reason": "ok"}')

    with pytest.raises(client.DomainCheckUnavailable):
        client.request_domain_check(domain="shop.example.com", token=TOKEN)


# --- transport failures -----------------------------------------------------------------


@CLIENT_OVERRIDES
def test_a_timeout_is_unavailable(monkeypatch):
    from knowledge import domain_check_client as client

    _capture_open(monkeypatch, error=TimeoutError("timed out"))

    with pytest.raises(client.DomainCheckUnavailable):
        client.request_domain_check(domain="shop.example.com", token=TOKEN)


@CLIENT_OVERRIDES
def test_a_refused_connection_is_unavailable(monkeypatch):
    from knowledge import domain_check_client as client

    _capture_open(monkeypatch, error=urllib.error.URLError("connection refused"))

    with pytest.raises(client.DomainCheckUnavailable):
        client.request_domain_check(domain="shop.example.com", token=TOKEN)
