"""Bounded, pinned website crawl (Task 7.02, Slice B).

Crawl policy, enforced here and in url_guard.py:

- robots.txt is read first. A 404 allows the crawl. A 5xx stops it (transient).
  A refused robots fetch disallows everything (fail closed).
- One request per page. After the first page of a host, at most one request per
  `per_host_delay_s`.
- Pages are fetched at the address that the lookup validated. `Host` and
  `sni_hostname` carry the site's name, so TLS verifies the certificate for the
  name while the connection goes to the validated address (DNS-rebinding safe).
- httpx does not follow redirects. Each hop is validated again: allowlist, URL
  policy, and address policy.
- A non-HTML response is refused before its body is read. A body over the cap is
  refused while streaming.
- Links are canonicalised and queued only inside the allowlist, up to max_depth.
- The page limit and the time budget stop the crawl and return what was fetched.

Security refusals (IngestionSecurityError) count as skipped pages. Other ingestion
errors count as failed pages. Neither aborts the crawl. The start URL is validated
before any request.

Nothing here writes to the store or calls Django. The wiring into stages.py and
the page-to-document handoff are open decisions (see the Task 7.02 proposal).
"""

from __future__ import annotations

import asyncio
import ipaddress
import time
from collections import deque
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from html.parser import HTMLParser
from urllib.robotparser import RobotFileParser

import httpx

from src.modules.knowledge.ingestion.errors import (
    IngestionError,
    IngestionSecurityError,
    TerminalIngestionError,
    TransientIngestionError,
)
from src.modules.knowledge.ingestion.url_guard import (
    DEFAULT_PORTS,
    Resolver,
    UnsafeUrlError,
    canonical_url,
    host_allowed,
    parse_url,
    resolve_public_addresses,
    validate_allowlist,
)

USER_AGENT = "SharpPaceKnowledgeBot/1.0"
ROBOTS_MAX_BYTES = 512 * 1024
_REDIRECT_CODES = frozenset({301, 302, 303, 307, 308})
_HTML_TYPES = frozenset({"text/html", "application/xhtml+xml"})

Sleep = Callable[[float], Awaitable[None]]
Clock = Callable[[], float]


class PageSkipped(IngestionSecurityError):
    """Policy skip of one page: wrong content type, over the size cap, or a refused
    hop."""

    error_code = "page_skipped"


class TooManyRedirectsError(TerminalIngestionError):
    """The redirect chain is longer than the limit. Counted as a failed page."""

    error_code = "too_many_redirects"


@dataclass(frozen=True, slots=True)
class CrawlLimits:
    max_pages: int = 50
    max_depth: int = 2
    total_budget_s: float = 120.0
    max_page_bytes: int = 5 * 1024 * 1024
    per_host_delay_s: float = 1.0


@dataclass(frozen=True, slots=True)
class CrawledPage:
    url: str
    fetched_at: datetime
    body: bytes


@dataclass(frozen=True, slots=True)
class CrawlResult:
    pages: tuple[CrawledPage, ...]
    pages_failed: int
    pages_skipped: int


@dataclass(frozen=True, slots=True)
class FetchOutcome:
    final_url: str
    status_code: int
    content_type: str
    body: bytes


@dataclass(frozen=True, slots=True)
class _Redirect:
    location: str


async def _read_response(
    response: httpx.Response,
    final_url: httpx.URL,
    *,
    accept: Callable[[str], bool],
    max_bytes: int,
) -> FetchOutcome | _Redirect:
    status = response.status_code
    if status in _REDIRECT_CODES:
        location = response.headers.get("location")
        if not location:
            raise TerminalIngestionError("redirect without a location")
        return _Redirect(location=location)
    if status == 429 or status >= 500:
        raise TransientIngestionError("site returned a retryable status")
    content_type = (
        response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    )
    if status != 200:
        return FetchOutcome(
            final_url=str(final_url),
            status_code=status,
            content_type=content_type,
            body=b"",
        )
    if not accept(content_type):
        raise PageSkipped("content type not accepted")
    body = bytearray()
    async for chunk in response.aiter_bytes():
        body.extend(chunk)
        if len(body) > max_bytes:
            raise PageSkipped("body exceeds the size cap")
    return FetchOutcome(
        final_url=str(final_url),
        status_code=200,
        content_type=content_type,
        body=bytes(body),
    )


class PinnedFetcher:
    """Fetches one URL, validating every hop and connecting to the validated address."""

    def __init__(
        self,
        *,
        resolver: Resolver | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        timeout_s: float = 10.0,
        max_redirects: int = 5,
    ) -> None:
        self._resolver = resolver
        self._transport = transport
        self._timeout = httpx.Timeout(timeout_s)
        self._max_redirects = max_redirects

    async def get(
        self,
        url: str,
        *,
        allowed_domains: Sequence[str],
        accept: Callable[[str], bool],
        max_bytes: int,
    ) -> FetchOutcome:
        current = url
        for _hop in range(self._max_redirects + 1):
            parsed = parse_url(current)
            host = parsed.host.lower().rstrip(".")
            if not host_allowed(host, allowed_domains):
                raise UnsafeUrlError("redirect or link leaves the allowed domains")
            port = parsed.port or DEFAULT_PORTS[parsed.scheme]
            addresses = await resolve_public_addresses(
                host, port, resolver=self._resolver
            )
            result = await self._request_pinned(
                parsed, host, port, addresses[0], accept=accept, max_bytes=max_bytes
            )
            if isinstance(result, _Redirect):
                current = str(parsed.join(result.location))
                continue
            return result
        raise TooManyRedirectsError("redirect limit reached")

    async def _request_pinned(
        self,
        parsed: httpx.URL,
        host: str,
        port: int,
        address: ipaddress.IPv4Address | ipaddress.IPv6Address,
        *,
        accept: Callable[[str], bool],
        max_bytes: int,
    ) -> FetchOutcome | _Redirect:
        ip_text = f"[{address}]" if address.version == 6 else str(address)
        pinned = f"{parsed.scheme}://{ip_text}:{port}{parsed.raw_path.decode('ascii')}"
        host_header = host if port == DEFAULT_PORTS[parsed.scheme] else f"{host}:{port}"
        headers = {
            "Host": host_header,
            "User-Agent": USER_AGENT,
            "Accept": "text/html;q=1.0, */*;q=0.1",
        }
        try:
            async with httpx.AsyncClient(
                transport=self._transport,
                follow_redirects=False,
                trust_env=False,
                timeout=self._timeout,
            ) as client:
                async with client.stream(
                    "GET",
                    pinned,
                    headers=headers,
                    extensions={"sni_hostname": host},
                ) as response:
                    return await _read_response(
                        response, parsed, accept=accept, max_bytes=max_bytes
                    )
        except httpx.TransportError as exc:
            raise TransientIngestionError("site unreachable or timed out") from exc


class _AnchorParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.hrefs: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "a":
            for name, value in attrs:
                if name == "href" and value:
                    self.hrefs.append(value)


def _extract_links(body: bytes) -> list[str]:
    parser = _AnchorParser()
    parser.feed(body.decode("utf-8", errors="replace"))
    parser.close()
    return parser.hrefs


def _candidate_url(base: str, href: str) -> str | None:
    """Resolve a link against the page it came from. None when it is unsafe or
    unparseable."""
    try:
        return canonical_url(parse_url(str(httpx.URL(base).join(href.strip()))))
    except (IngestionSecurityError, httpx.InvalidURL, ValueError):
        return None


def _is_html(content_type: str) -> bool:
    return content_type in _HTML_TYPES


async def _load_robots(
    fetcher: PinnedFetcher, start: httpx.URL, allowed: Sequence[str]
) -> RobotFileParser:
    robots_url = f"{start.scheme}://{start.netloc.decode('ascii')}/robots.txt"
    parser = RobotFileParser()
    try:
        outcome = await fetcher.get(
            robots_url,
            allowed_domains=allowed,
            accept=lambda _content_type: True,
            max_bytes=ROBOTS_MAX_BYTES,
        )
    except IngestionSecurityError:
        parser.parse(["User-agent: *", "Disallow: /"])
        return parser
    if outcome.status_code == 200:
        parser.parse(outcome.body.decode("utf-8", errors="replace").splitlines())
    else:
        parser.parse([])
    return parser


async def crawl_site(
    start_url: str,
    *,
    allowed_domains: Sequence[str],
    fetcher: PinnedFetcher,
    limits: CrawlLimits | None = None,
    sleep: Sleep = asyncio.sleep,
    clock: Clock = time.monotonic,
) -> CrawlResult:
    limits = limits or CrawlLimits()
    allowed = validate_allowlist(allowed_domains)
    start_parsed = parse_url(start_url)
    if not host_allowed(start_parsed.host, allowed):
        raise UnsafeUrlError("start url is outside the allowed domains")
    start = canonical_url(start_parsed)

    robots = await _load_robots(fetcher, start_parsed, allowed)
    started = clock()
    queue: deque[tuple[str, int]] = deque([(start, 0)])
    seen: set[str] = {start}
    fetched_hosts: set[str] = set()
    pages: list[CrawledPage] = []
    failed = 0
    skipped = 0

    while queue and len(pages) < limits.max_pages:
        if clock() - started > limits.total_budget_s:
            break
        url, depth = queue.popleft()
        parsed = parse_url(url)
        if not robots.can_fetch(USER_AGENT, url):
            skipped += 1
            continue
        host = parsed.host.lower()
        if host in fetched_hosts:
            await sleep(limits.per_host_delay_s)
        fetched_hosts.add(host)
        try:
            outcome = await fetcher.get(
                url,
                allowed_domains=allowed,
                accept=_is_html,
                max_bytes=limits.max_page_bytes,
            )
        except IngestionSecurityError:
            skipped += 1
            continue
        except IngestionError:
            failed += 1
            continue
        if outcome.status_code != 200:
            failed += 1
            continue

        pages.append(
            CrawledPage(
                url=canonical_url(parse_url(outcome.final_url)),
                fetched_at=datetime.now(UTC),
                body=outcome.body,
            )
        )
        if depth >= limits.max_depth:
            continue
        for href in _extract_links(outcome.body):
            candidate = _candidate_url(outcome.final_url, href)
            if candidate is None or candidate in seen:
                continue
            if not host_allowed(parse_url(candidate).host, allowed):
                continue
            seen.add(candidate)
            queue.append((candidate, depth + 1))

    return CrawlResult(pages=tuple(pages), pages_failed=failed, pages_skipped=skipped)
