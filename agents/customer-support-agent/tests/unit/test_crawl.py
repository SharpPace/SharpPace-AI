"""Bounded, pinned website crawl (Task 7.02, Slice B.2).

RED until the owner incorporates task-7.02-proposal.md: src.modules.knowledge.
ingestion.crawl does not exist yet. The tests run the real PinnedFetcher over
httpx.MockTransport, so they check what goes on the wire: the connection goes to
the validated IP, with the site's hostname in Host and in the sni_hostname
extension. DNS is an injected resolver; no test touches the network.
"""

from __future__ import annotations

import httpx
import pytest

from src.modules.knowledge.ingestion import crawl as crawl_mod
from src.modules.knowledge.ingestion.errors import (
    IngestionSecurityError,
    TransientIngestionError,
)

SITE_IP = "93.184.216.34"
SITE = "shop.example.com"
ALLOWED = [SITE]


async def _resolver(host, port):
    if host == "internal.example.com":
        return ["10.0.0.9"]
    if host == SITE:
        return [SITE_IP]
    if host == "shop-partner.example.net":
        return ["198.51.100.7"]
    raise OSError("unknown host")


def _html(*links: str) -> bytes:
    anchors = "".join(f'<a href="{href}">x</a>' for href in links)
    return f"<html><body>{anchors}</body></html>".encode()


def _fetcher(handler, seen=None):
    def wrapped(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(
                {
                    "ip": request.url.host,
                    "host_header": request.headers.get("host"),
                    "sni": request.extensions.get("sni_hostname"),
                    "path": request.url.raw_path.decode(),
                }
            )
        return handler(request)

    return crawl_mod.PinnedFetcher(
        resolver=_resolver,
        transport=httpx.MockTransport(wrapped),
        timeout_s=5.0,
        max_redirects=5,
    )


def _route(pages: dict[str, httpx.Response], robots: httpx.Response | None = None):
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.raw_path.decode()
        if path == "/robots.txt":
            return robots or httpx.Response(404)
        return pages.get(path, httpx.Response(404))

    return handler


async def _no_sleep(seconds):
    return None


def _crawl(
    fetcher, *, limits=None, sleep=_no_sleep, clock=None, start=f"https://{SITE}/"
):
    return crawl_mod.crawl_site(
        start,
        allowed_domains=ALLOWED,
        fetcher=fetcher,
        limits=limits or crawl_mod.CrawlLimits(),
        sleep=sleep,
        clock=clock or (lambda: 0.0),
    )


# --- Pinning -----------------------------------------------------------------


async def test_connection_goes_to_the_validated_ip_with_hostname_in_host_and_sni():
    seen: list[dict] = []
    pages = {
        "/": httpx.Response(200, headers={"content-type": "text/html"}, content=_html())
    }
    result = await _crawl(_fetcher(_route(pages), seen))

    assert len(result.pages) == 1
    first = [s for s in seen if s["path"] == "/"][0]
    assert first["ip"] == SITE_IP
    assert first["host_header"] == SITE
    assert first["sni"] == SITE


async def test_dns_is_resolved_once_per_hop_and_the_first_validated_address_is_used():
    """DNS rebinding: a second answer must never change where the connection goes."""
    answers = iter([[SITE_IP], ["10.0.0.5"], ["10.0.0.5"]])
    seen: list[dict] = []

    async def rebinding_resolver(host, port):
        return next(answers)

    fetcher = crawl_mod.PinnedFetcher(
        resolver=rebinding_resolver,
        transport=httpx.MockTransport(
            lambda req: (
                seen.append({"ip": req.url.host, "host": req.headers.get("host")})
                or httpx.Response(
                    200, headers={"content-type": "text/html"}, content=_html()
                )
            )
        ),
        timeout_s=5.0,
        max_redirects=5,
    )
    await fetcher.get(
        f"https://{SITE}/a",
        allowed_domains=ALLOWED,
        accept=lambda ct: True,
        max_bytes=1024,
    )
    assert seen == [{"ip": SITE_IP, "host": SITE}]


# --- Redirects ---------------------------------------------------------------


async def test_redirect_to_a_disallowed_domain_is_skipped_and_not_requested():
    seen: list[dict] = []
    pages = {
        "/": httpx.Response(
            200, headers={"content-type": "text/html"}, content=_html("/go")
        ),
        "/go": httpx.Response(
            302, headers={"location": "https://shop-partner.example.net/x"}
        ),
    }
    result = await _crawl(_fetcher(_route(pages), seen))

    assert result.pages_skipped == 1
    assert all(s["host_header"] != "shop-partner.example.net" for s in seen)


async def test_redirect_to_a_private_address_is_skipped():
    pages = {
        "/": httpx.Response(
            200, headers={"content-type": "text/html"}, content=_html("/go")
        ),
        "/go": httpx.Response(
            302, headers={"location": "https://internal.example.com/admin"}
        ),
    }
    result = await _crawl(_fetcher(_route(pages)))
    assert result.pages_skipped == 1
    assert len(result.pages) == 1


async def test_redirect_chain_longer_than_the_limit_is_a_failed_page():
    def loop(request):
        return httpx.Response(302, headers={"location": f"https://{SITE}/loop"})

    pages = {
        "/": httpx.Response(
            200, headers={"content-type": "text/html"}, content=_html("/loop")
        )
    }
    handler = _route(pages)

    def routed(request):
        if request.url.raw_path.decode() == "/loop":
            return loop(request)
        return handler(request)

    result = await _crawl(_fetcher(routed))
    assert result.pages_failed == 1


async def test_redirect_to_the_same_site_is_followed():
    pages = {
        "/": httpx.Response(
            200, headers={"content-type": "text/html"}, content=_html("/old")
        ),
        "/old": httpx.Response(301, headers={"location": "/new"}),
        "/new": httpx.Response(
            200, headers={"content-type": "text/html"}, content=_html()
        ),
    }
    result = await _crawl(_fetcher(_route(pages)))
    assert [p.url for p in result.pages] == [f"https://{SITE}/", f"https://{SITE}/new"]


# --- Content and size --------------------------------------------------------


async def test_non_html_is_skipped_before_the_body_is_read():
    class _Tracked(httpx.AsyncByteStream):
        read = False

        async def __aiter__(self):
            type(self).read = True
            yield b"%PDF-1.7 ..."

    async def handler(request):
        return httpx.Response(
            200, headers={"content-type": "application/pdf"}, stream=_Tracked()
        )

    fetcher = crawl_mod.PinnedFetcher(
        resolver=_resolver,
        transport=httpx.MockTransport(handler),
        timeout_s=5.0,
        max_redirects=5,
    )
    with pytest.raises(IngestionSecurityError):
        await fetcher.get(
            f"https://{SITE}/file.pdf",
            allowed_domains=ALLOWED,
            accept=lambda ct: ct == "text/html",
            max_bytes=1024,
        )
    assert _Tracked.read is False


async def test_body_over_the_cap_is_skipped():
    pages = {
        "/": httpx.Response(
            200, headers={"content-type": "text/html"}, content=_html("/big")
        ),
        "/big": httpx.Response(
            200, headers={"content-type": "text/html"}, content=b"x" * 2048
        ),
    }
    limits = crawl_mod.CrawlLimits(max_page_bytes=1024)
    result = await _crawl(_fetcher(_route(pages)), limits=limits)
    assert result.pages_skipped == 1
    assert len(result.pages) == 1


async def test_http_error_page_is_failed_not_skipped():
    pages = {
        "/": httpx.Response(
            200, headers={"content-type": "text/html"}, content=_html("/gone")
        ),
        "/gone": httpx.Response(404),
    }
    result = await _crawl(_fetcher(_route(pages)))
    assert result.pages_failed == 1
    assert result.pages_skipped == 0


async def test_server_error_on_a_page_is_transient_then_counted_failed():
    pages = {
        "/": httpx.Response(
            200, headers={"content-type": "text/html"}, content=_html("/broken")
        ),
        "/broken": httpx.Response(503),
    }
    result = await _crawl(_fetcher(_route(pages)))
    assert result.pages_failed == 1


# --- Robots and etiquette ----------------------------------------------------


async def test_robots_disallow_stops_the_path_being_fetched():
    seen: list[dict] = []
    pages = {
        "/": httpx.Response(
            200, headers={"content-type": "text/html"}, content=_html("/private/a")
        ),
        "/private/a": httpx.Response(
            200, headers={"content-type": "text/html"}, content=_html()
        ),
    }
    robots = httpx.Response(
        200,
        headers={"content-type": "text/plain"},
        content=b"User-agent: *\nDisallow: /private/\n",
    )
    result = await _crawl(_fetcher(_route(pages, robots=robots), seen))

    assert result.pages_skipped == 1
    assert all(s["path"] != "/private/a" for s in seen)


async def test_robots_server_error_fails_closed_with_a_transient_error():
    pages = {
        "/": httpx.Response(200, headers={"content-type": "text/html"}, content=_html())
    }
    with pytest.raises(TransientIngestionError):
        await _crawl(_fetcher(_route(pages, robots=httpx.Response(503))))


async def test_robots_missing_allows_the_crawl():
    pages = {
        "/": httpx.Response(200, headers={"content-type": "text/html"}, content=_html())
    }
    result = await _crawl(_fetcher(_route(pages, robots=httpx.Response(404))))
    assert len(result.pages) == 1


async def test_one_second_delay_between_requests_to_the_same_host():
    pages = {
        "/": httpx.Response(
            200, headers={"content-type": "text/html"}, content=_html("/a")
        ),
        "/a": httpx.Response(
            200, headers={"content-type": "text/html"}, content=_html()
        ),
    }
    waits: list[float] = []

    async def record(seconds):
        waits.append(seconds)

    await _crawl(_fetcher(_route(pages)), sleep=record)
    assert waits == [1.0]


# --- Bounds ------------------------------------------------------------------


async def test_page_limit_stops_the_crawl():
    links = tuple(f"/p{i}" for i in range(10))
    pages = {
        "/": httpx.Response(
            200, headers={"content-type": "text/html"}, content=_html(*links)
        )
    }
    for link in links:
        pages[link] = httpx.Response(
            200, headers={"content-type": "text/html"}, content=_html()
        )
    limits = crawl_mod.CrawlLimits(max_pages=3)
    result = await _crawl(_fetcher(_route(pages)), limits=limits)
    assert len(result.pages) == 3


async def test_depth_limit_does_not_follow_links_from_the_deepest_page():
    pages = {
        "/": httpx.Response(
            200, headers={"content-type": "text/html"}, content=_html("/d1")
        ),
        "/d1": httpx.Response(
            200, headers={"content-type": "text/html"}, content=_html("/d2")
        ),
        "/d2": httpx.Response(
            200, headers={"content-type": "text/html"}, content=_html("/d3")
        ),
        "/d3": httpx.Response(
            200, headers={"content-type": "text/html"}, content=_html()
        ),
    }
    limits = crawl_mod.CrawlLimits(max_depth=2)
    result = await _crawl(_fetcher(_route(pages)), limits=limits)
    assert [p.url for p in result.pages] == [
        f"https://{SITE}/",
        f"https://{SITE}/d1",
        f"https://{SITE}/d2",
    ]


async def test_time_budget_stops_the_crawl_without_raising():
    ticks = iter(range(0, 10_000, 200))
    pages = {
        "/": httpx.Response(
            200, headers={"content-type": "text/html"}, content=_html("/a")
        ),
        "/a": httpx.Response(
            200, headers={"content-type": "text/html"}, content=_html()
        ),
    }
    limits = crawl_mod.CrawlLimits(total_budget_s=120.0)
    result = await _crawl(
        _fetcher(_route(pages)), limits=limits, clock=lambda: float(next(ticks))
    )
    assert len(result.pages) <= 1


# --- Links and canonicalisation ----------------------------------------------


async def test_external_and_unsafe_links_are_not_queued():
    pages = {
        "/": httpx.Response(
            200,
            headers={"content-type": "text/html"},
            content=_html(
                "https://shop-partner.example.net/x",
                "mailto:owner@shop.example.com",
                "javascript:alert(1)",
                "https://user:pw@shop.example.com/creds",
                "https://internal.example.com/admin",
            ),
        ),
    }
    seen: list[dict] = []
    result = await _crawl(_fetcher(_route(pages), seen))
    assert len(result.pages) == 1
    assert {s["host_header"] for s in seen} == {SITE}


async def test_duplicate_links_with_tracking_parameters_are_fetched_once():
    pages = {
        "/": httpx.Response(
            200,
            headers={"content-type": "text/html"},
            content=_html("/a?utm_source=x", "/a#top", "/a/", "/a"),
        ),
        "/a": httpx.Response(
            200, headers={"content-type": "text/html"}, content=_html()
        ),
    }
    seen: list[dict] = []
    await _crawl(_fetcher(_route(pages), seen))
    assert [s["path"] for s in seen if s["path"] != "/robots.txt"].count("/a") == 1


async def test_start_url_that_is_not_allowed_is_refused_before_any_request():
    seen: list[dict] = []
    with pytest.raises(IngestionSecurityError):
        await _crawl(
            _fetcher(_route({}), seen), start="https://shop-partner.example.net/"
        )
    assert seen == []
