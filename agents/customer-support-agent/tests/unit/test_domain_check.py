"""Task 7.02b — Domain ownership check, AI side (RED).

Written before the code exists (CLAUDE.md section 4, step 4). RED until the owner
incorporates docs/engineering/proposals/task-7.02b-domain-verification-proposal.md.

Until then every test fails with ModuleNotFoundError for
`src.modules.knowledge.verification` (or `.checker` / `.routes`), which is the
expected failure: the module does not exist yet.

Two groups:
- checker: `check_domain_token` over the real PinnedFetcher on httpx.MockTransport,
  with an injected resolver. Checks what the check reports for each outcome.
- route: the signed POST /api/v1/knowledge/internal/domain-checks, through the real
  app. The fetcher is replaced by a MockTransport-backed one, so no network is used.

No test touches the network or a real DNS resolver.
"""

from __future__ import annotations

import json

import httpx
import pytest

from src.modules.knowledge.ingestion import crawl as crawl_mod
from tests.conftest import INTERNAL_TOKEN, sign_body

SITE = "shop.example.com"
SITE_IP = "93.184.216.34"
VERIFY_PATH = "/.well-known/sharppace-verify.txt"
ROUTE = "/api/v1/knowledge/internal/domain-checks"
TOKEN = "Zk3vQ9pL7sWx2NmR8tYb4hJc6uAe1dFg"  # 32 characters, as issued


async def _resolver(host, port):
    if host == SITE:
        return [SITE_IP]
    if host == "internal.example.com":
        return ["10.0.0.9"]
    if host == "shop-partner.example.net":
        return ["198.51.100.7"]
    raise OSError("unknown host")


def _serve(*, status=200, body=b"", location=None):
    """A site that serves the token file at the verify path and nothing else."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.raw_path.decode() != VERIFY_PATH:
            return httpx.Response(404)
        headers = {"location": location} if location else {}
        return httpx.Response(status, content=body, headers=headers)

    return handler


def _fetcher(handler):
    return crawl_mod.PinnedFetcher(
        resolver=_resolver,
        transport=httpx.MockTransport(handler),
        timeout_s=5.0,
        max_redirects=5,
    )


async def _check(handler, *, token=TOKEN, domain=SITE):
    from src.modules.knowledge.verification.checker import check_domain_token

    return await check_domain_token(
        domain=domain, token=token, fetcher=_fetcher(handler)
    )


# --- checker: the outcome for each case ------------------------------------------


async def test_matching_token_file_is_verified_with_reason_ok():
    result = await _check(_serve(body=TOKEN.encode()))

    assert result.verified is True
    assert result.reason == "ok"


async def test_token_file_with_a_trailing_newline_is_still_verified():
    result = await _check(_serve(body=(TOKEN + "\n").encode()))

    assert result.verified is True
    assert result.reason == "ok"


async def test_a_different_token_in_the_file_is_a_mismatch():
    result = await _check(_serve(body=b"Zz" * 16))

    assert result.verified is False
    assert result.reason == "mismatch"


async def test_the_token_followed_by_other_text_is_a_mismatch():
    result = await _check(_serve(body=(TOKEN + " and more text").encode()))

    assert result.verified is False
    assert result.reason == "mismatch"


async def test_a_file_that_is_not_utf8_is_a_mismatch():
    result = await _check(_serve(body=b"\xff\xfe\xfd"))

    assert result.verified is False
    assert result.reason == "mismatch"


async def test_a_missing_file_is_not_found():
    result = await _check(_serve(status=404))

    assert result.verified is False
    assert result.reason == "not_found"


async def test_an_oversized_file_is_too_large_and_never_read_in_full():
    result = await _check(_serve(body=b"x" * 2048))

    assert result.verified is False
    assert result.reason == "too_large"


async def test_a_domain_that_resolves_to_a_private_address_is_unsafe():
    result = await _check(_serve(body=TOKEN.encode()), domain="internal.example.com")

    assert result.verified is False
    assert result.reason == "unsafe"


async def test_a_domain_that_does_not_resolve_is_not_resolvable():
    result = await _check(_serve(body=TOKEN.encode()), domain="nowhere.example.com")

    assert result.verified is False
    assert result.reason == "not_resolvable"


async def test_a_server_error_is_unreachable():
    result = await _check(_serve(status=503))

    assert result.verified is False
    assert result.reason == "unreachable"


async def test_a_redirect_off_the_domain_is_unsafe():
    result = await _check(
        _serve(
            status=302, location="https://shop-partner.example.net/sharppace-verify.txt"
        )
    )

    assert result.verified is False
    assert result.reason == "unsafe"


async def test_the_result_never_carries_the_file_contents():
    result = await _check(_serve(body=TOKEN.encode()))

    assert set(result.model_dump()) == {"verified", "reason"}


# --- route: signed POST /api/v1/knowledge/internal/domain-checks ---------------------


class _FakeNonceStore:
    def __init__(self):
        self.seen: set[str] = set()

    def check_and_record(self, nonce, *, now, ttl_seconds):
        if nonce in self.seen:
            return False
        self.seen.add(nonce)
        return True


@pytest.fixture
def fetch_log(monkeypatch):
    """Replaces the route's fetcher with one that serves the token file and records
    calls."""
    from src.modules.knowledge.verification import routes as routes_mod

    log: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        log.append({"host": request.url.host, "path": request.url.raw_path.decode()})
        if request.url.raw_path.decode() != VERIFY_PATH:
            return httpx.Response(404)
        return httpx.Response(200, content=TOKEN.encode())

    def factory(*, timeout_s):
        return _fetcher(handler)

    monkeypatch.setattr(routes_mod, "PinnedFetcher", factory)
    return log


@pytest.fixture
def signed_app(settings):
    from src.main import create_app

    return create_app(settings=settings, nonce_store=_FakeNonceStore())


async def _post(
    app, payload, *, token=INTERNAL_TOKEN, nonce="nonce-domain-0001", sign=True
):
    body = json.dumps(payload).encode()
    if sign:
        headers = sign_body(body, token=token, method="POST", path=ROUTE, nonce=nonce)
    else:
        headers = {"Content-Type": "application/json"}
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://ai.test"
    ) as client:
        return await client.post(ROUTE, content=body, headers=headers)


async def test_route_refuses_an_unsigned_request_and_fetches_nothing(
    signed_app, fetch_log
):
    response = await _post(signed_app, {"domain": SITE, "token": TOKEN}, sign=False)

    assert response.status_code in {401, 403}
    assert fetch_log == []


async def test_route_refuses_a_signature_made_with_another_token(signed_app, fetch_log):
    response = await _post(
        signed_app,
        {"domain": SITE, "token": TOKEN},
        token="some-other-internal-token-0123456789",
    )

    assert response.status_code in {401, 403}
    assert fetch_log == []


async def test_route_returns_the_check_result_for_a_signed_request(
    signed_app, fetch_log
):
    response = await _post(signed_app, {"domain": SITE, "token": TOKEN})

    assert response.status_code == 200, response.text
    assert response.json() == {"verified": True, "reason": "ok"}
    assert fetch_log[0]["path"] == VERIFY_PATH


async def test_route_refuses_a_replayed_nonce(signed_app, fetch_log):
    first = await _post(
        signed_app, {"domain": SITE, "token": TOKEN}, nonce="nonce-replay-01"
    )
    second = await _post(
        signed_app, {"domain": SITE, "token": TOKEN}, nonce="nonce-replay-01"
    )

    assert first.status_code == 200, first.text
    assert second.status_code in {401, 403}
    assert len(fetch_log) == 1


async def test_route_refuses_extra_fields(signed_app, fetch_log):
    response = await _post(
        signed_app,
        {"domain": SITE, "token": TOKEN, "callback_url": "https://evil.example"},
    )

    assert response.status_code in {400, 422}
    assert fetch_log == []


async def test_route_refuses_a_token_shorter_than_the_issued_length(
    signed_app, fetch_log
):
    response = await _post(signed_app, {"domain": SITE, "token": "short"})

    assert response.status_code in {400, 422}
    assert fetch_log == []


async def test_route_response_carries_only_verified_and_reason(signed_app, fetch_log):
    response = await _post(signed_app, {"domain": SITE, "token": TOKEN})

    assert TOKEN not in response.text
    assert set(response.json()) == {"verified", "reason"}


# --- gaps: size boundary, invalid domain, configured timeout --------------------------


async def test_a_token_file_of_exactly_1024_bytes_is_read():
    body = (TOKEN + " " * (1024 - len(TOKEN))).encode()
    assert len(body) == 1024

    result = await _check(_serve(body=body))

    assert result.verified is True
    assert result.reason == "ok"


async def test_a_token_file_of_1025_bytes_is_too_large():
    body = (TOKEN + " " * (1025 - len(TOKEN))).encode()
    assert len(body) == 1025

    result = await _check(_serve(body=body))

    assert result.verified is False
    assert result.reason == "too_large"


async def test_a_domain_that_is_not_a_hostname_is_unsafe():
    result = await _check(_serve(body=TOKEN.encode()), domain="not a domain")

    assert result.verified is False
    assert result.reason == "unsafe"


async def test_route_fetches_with_the_configured_timeout(
    signed_app, monkeypatch, settings
):
    from src.modules.knowledge.verification import routes as routes_mod

    timeouts: list[float] = []

    def factory(*, timeout_s):
        timeouts.append(timeout_s)
        return _fetcher(_serve(body=TOKEN.encode()))

    monkeypatch.setattr(routes_mod, "PinnedFetcher", factory)

    response = await _post(signed_app, {"domain": SITE, "token": TOKEN})

    assert response.status_code == 200, response.text
    assert timeouts == [settings.ingest_per_request_timeout_s]
