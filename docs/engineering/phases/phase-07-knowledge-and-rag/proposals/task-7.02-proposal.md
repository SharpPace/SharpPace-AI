# Task 7.02 — Website ingestion security, Slice B.1 (URL policy and bounded pinned crawl) — Proposal

Status: **APPROVED by project owner (2026-12-10) for Slice B.1 (`url_guard.py`, `crawl.py`, tests). Owner to incorporate the two full files in §8.** The assistant does not edit `ai/src/` directly (CLAUDE.md §4).

**Correction after the first test run (2026-12-10):** three lines in the incorporated code use attributes that do not exist in the installed httpx 0.29.0. Required changes, in the files as incorporated:
- `url_guard.py`, `parse_url`: replace `if "@" in url.authority:` with `if url.userinfo:`.
- `url_guard.py`, `canonical_url`: replace `raw_query = url.raw_path.decode("ascii").partition("?")[2]` with `raw_query = url.query.decode("ascii")`.
- `crawl.py`, `_load_robots`: replace `start.authority` with `start.netloc.decode("ascii")`.

With these three changes, `test_url_guard.py` and `test_crawl.py` pass 80 of 80 in a scratch copy of `ai/`. The repository has not been changed. The 33 failures in the first run came from `authority` alone. The coverage failure in that run (31%) came from running two files without the rest of the suite, and is not a defect.

Approval scope and recorded decisions (§7). The approval covers the design; the owner's answers to decisions 1–10 were not given separately, so the recommended or default choice is recorded for each:
- **Gate (decision 2): OPEN.** Legal review and domain-verification UX are not confirmed in the repository. Incorporation may proceed on the module design, but **nothing in this slice may be wired to a live website source until the owner confirms the legal review.**
- Decision 3 (handoff): deferred to the wiring proposal. Recommendation A is the working assumption.
- Decision 4 (allowlist): exact hostname plus subdomains, no public-suffix list.
- Decision 5 (limits): `CrawlLimits` defaults in code, unchanged.
- Decision 6 (User-Agent contact URL): **OPEN.** `SharpPaceKnowledgeBot/1.0` until a contact URL is supplied.
- Decisions 7 to 10: as recommended (network egress deferred to Terraform approval; real-HTTPS opt-in test and crawl-level DNS test to be added only on request; robots fail-closed and per-host delay rules as written).

## 1. Scope of this proposal, and what it does not cover

Task 7.02 has several parts. This proposal covers **only the security core**, which has no dependency on Django or on the stage wiring:

| Part | In this proposal? | Why |
|---|---|---|
| URL policy: scheme, credentials, ports, IP-literal refusal, domain allowlist | **Yes** (`url_guard.py`) | Core of the SSRF controls in PRD §7.3 and consolidated Slice B |
| Address policy: private, loopback, link-local, CGNAT, NAT64, 6to4, IPv4-mapped | **Yes** (`url_guard.py`) | Core of the SSRF controls |
| Pinned fetch: connect to the validated IP, `Host` and `sni_hostname` carry the name | **Yes** (`crawl.py`) | DNS-rebinding control |
| Redirect validation on every hop | **Yes** (`crawl.py`) | PRD §7.3 |
| `robots.txt`, 1 s per-host delay, page / depth / time / byte limits, non-HTML skip | **Yes** (`crawl.py`) | Consolidated Slice B and PRD §7.3 |
| Wiring into `stages.py` (website branch) | **No** | Blocked: see §2 |
| Page-to-document handoff to Django | **No** | Blocked: see §2 |
| Domain verification (`domain_verified_at` flow, DNS TXT or meta tag) | **No** | Separate task; see §2 |
| Network-level egress policy (IMDSv2 hop limit, firewall rules) | **No** | Infrastructure change; needs owner approval (CLAUDE.md §7) |

`stages.py` keeps refusing website sources (`SourceNotEnabledError`). `test_stages.py::test_website_refused_in_slice_a` stays green and is not changed by this proposal.

## 2. Blockers for the rest of 7.02 (owner decisions needed)

1. **Legal review and domain-verification UX.** Consolidated proposal §10.3 says both must be complete before Slice B starts. I cannot confirm either from the repository. Please confirm before this proposal is incorporated, or tell me if you want this slice to wait.
2. **Crawl-to-chunk handoff (architectural).** The chunk stage reads one stored document per job (`/content/`), and the vector store requires a `document_id` on every chunk (`ChunkRepository.replace_source_chunks` rejects `None`). A crawl produces many pages, and no Django endpoint creates per-page documents. Options:
   - **A (recommended):** a signed Django endpoint that creates one `KnowledgeDocument` per crawled page (stored in `default_storage`, with `content_sha256`), so the existing chunk stage works per document with no store change.
   - **B:** one bundled document per crawl. This needs a new document format and a chunk-level page reference, so it changes the store contract.
   This needs a decision before the wiring proposal.
3. **Domain verification.** No flow sets `domain_verified_at` yet (the field exists and is nullable). Until it is built, no website source can be verified, so the feature stays off. This is a separate proposal (7.02b).
4. **Payload fields.** The internal job payload (`InternalJobPayloadView`) does not carry the website URL, `config.allowed_domains`, or `domain_verified_at`. The wiring proposal must add them.

## 3. Source check (CLAUDE.md §8a)

| Source | What it says | Outcome |
|---|---|---|
| Amos production pack, `amos-production-guide-11-ai-guardrails-safety.md` (via `amos-remote`) | Domain allowlist per job, enforced in code and at the network layer; re-check redirects; reject private IP ranges to stop SSRF; treat scraped content as data, never instructions. | **Adopted** in code (this proposal). **Network-layer enforcement is recommended and deferred** (see §2 and owner decision 7). |
| Amos FastAPI pack, `amos-fastapi-testing.md` (via `amos-remote`) | Mock external services; never depend on the real network; mark tests; show each red test failing for the right reason. | **Adopted.** All tests use an injected resolver and `httpx.MockTransport`. The red phase was run and showed `ImportError`. |
| Context7 `/encode/httpx` (queried; the served documentation is current, not 0.29.0 specifically) | `sni_hostname` request extension connects to an explicit IP while keeping a hostname for `Host` and TLS verification. `AsyncClient` defaults: `follow_redirects=False`, `trust_env=True`. `URL.join` resolves relative `Location` values. **Correction (found on the first run):** the installed httpx is 0.29.0, where `URL.netloc`, `URL.userinfo`, `URL.query` and `URL.raw_path` are **bytes**, and `URL.authority` does not exist. The newer docs page that Context7 served used different types. The code must use the installed version's names (see the correction note at the top). | **Adopted.** Pinning uses the extension. Redirects stay off and are validated by hand. `trust_env=False` is an addition of this proposal: it stops proxy environment variables from sending a request past the validated address. The code uses only these documented attributes. Not confirmed by Context7: `httpx.MockTransport` (used by the tests) and `httpx.TransportError` / `httpx.InvalidURL`. The first GREEN run after incorporation is the check for these. |
| Python standard library: `ipaddress`, `socket`, `urllib.robotparser`, `html.parser`, `urllib.parse` | Not third-party libraries, so Context7 was not queried. Their behaviour (`is_global`, `ipv4_mapped`, `sixtofour`, the CGNAT range) is checked by the tests rather than assumed. | **Adopted.** No new dependency. |
| Project `CLAUDE.md` §6 (security rules) | Allowlisted domains; page, depth and time limits; redirect validation; block private and internal IP ranges. | **Adopted.** |
| Project `CLAUDE.md` §3 and PRD §7.3 | Manual refresh only; no scheduled crawling. | **Adopted.** The crawl runs only when a job is dispatched. |
| Consolidated proposal §7 and P7-OD10 | Registrable-domain allowlist, `httpx.URL`, IPv4-mapped / NAT64 / 6to4 unwrap, IP-pinning transport, ports 80 and 443, streaming 5 MB cap, `Content-Type` check, canonicalisation, 1 s per-host delay, 50 pages, depth 2, 120 s budget. | **Adopted with one change.** The allowlist is exact host plus subdomains, not a registrable-domain match, because a public-suffix list is not in the approved stack (owner decision 4). |

No Amos or Context7 recommendation changes an approved project decision. No new dependency is added.

## 4. Behaviour

### 4.1 URL policy (`url_guard.py`)
- Accepted: `http` or `https`; no URL credentials; port absent or the scheme's default (80 or 443); a host name, not an IP literal.
- Allowlist: a host is allowed when it equals an allowlisted domain or ends with `.` plus one. Entries must be plain hostnames (at least two labels, no wildcard, no port, no path, not an IP).
- Canonical form: lowercase scheme and host, default port removed, fragment removed, `utm_*`, `fbclid` and `gclid` removed, query sorted, trailing slash removed except at the root.

### 4.2 Address policy
- An address is public only if, after unwrapping IPv4-mapped (`::ffff:a.b.c.d`), NAT64 (`64:ff9b::/96`) and 6to4 (`2002::/16`) forms, it is `is_global`, not multicast, not unspecified, and not in `100.64.0.0/10`.
- Resolution: every answer must be public. If **any** answer is private, the whole lookup is refused. An empty answer or a DNS error is a terminal `dns_failed`.

### 4.3 Pinned fetch (`crawl.py`, `PinnedFetcher`)
- For each hop: parse, check the allowlist, resolve, check every address, then connect to the **first validated address**. The request URL uses that IP, `Host` carries the site name (plus the port if non-default), and `sni_hostname` carries the site name.
- httpx is used with `follow_redirects=False` and `trust_env=False`. A 3xx response yields the `Location` as the next hop, which is validated again from the start. Hops are capped at `max_redirects` (5).
- A new client is created per hop, so no connection pool can keep a pinned connection after the policy changes.
- Status handling: 3xx follows the redirect; 429 and 5xx are transient; other non-200 statuses are returned as an outcome with no body; a 200 is checked against `accept` **before** the body is read; the body is streamed with a byte cap.

### 4.4 Crawl (`crawl.py`, `crawl_site`)
- The start URL is validated before any request. A refused start URL raises `UnsafeUrlError` and makes no request.
- `robots.txt`: a 200 is parsed. A 4xx allows the crawl (no robots file). A 5xx raises a transient error and stops the crawl. A refused robots fetch (redirect off-site, cap exceeded, private address) **disallows everything** (fail closed).
- Queue: breadth-first from the start URL. Links are resolved against the final URL of the page, canonicalised, and queued only if they are on the allowlist, unseen, and within `max_depth`. `mailto:`, `javascript:`, URLs with credentials and foreign hosts are dropped silently.
- Limits: `max_pages` (50), `max_depth` (2), `total_budget_s` (120, measured by an injectable clock), `max_page_bytes` (5 MB). Reaching a limit stops the crawl and returns what was fetched. It does not raise.
- Politeness: `per_host_delay_s` (1.0) is applied before each page request to a host that has already been requested as a page. It is not applied to the robots fetch or to the first page of a host.
- Outcomes: a security refusal (`IngestionSecurityError`, including `PageSkipped`) counts as **skipped**. Any other ingestion error (transient, 4xx, 5xx, too many redirects, DNS failure) counts as **failed**. Neither aborts the crawl.
- Pages recorded: only 200 HTML. The recorded URL is the canonical form of the final URL after redirects.

### 4.5 Failure codes
`unsafe_url` (policy), `page_skipped`, `dns_failed`, `too_many_redirects`, `transient`, `terminal`. Only codes reach logs. No URLs, no content (CLAUDE.md §6, `errors.py`).

## 5. Security impact
- **SSRF:** blocked by the allowlist, the address policy, the pinned connection, and per-hop validation. The unit tests include cloud metadata (`169.254.169.254`), loopback, private ranges, CGNAT, multicast, IPv4-mapped, NAT64 and 6to4 forms.
- **DNS rebinding:** a second DNS answer cannot change the connection target, because the target is chosen once per hop from the validated answer set and the request goes to that IP.
- **Redirect abuse:** each hop is re-validated; a redirect to a foreign or private host is a skipped page.
- **Prompt injection:** this slice only fetches and parses. Crawled text is not passed to any model in this slice. The wiring proposal must keep that text in the data path (delimited, escaped), as in P7-OD9.
- **Resource limits:** page, depth, time, redirect and byte caps, plus a per-host delay.
- **Secrets:** no credentials are sent. `trust_env=False` keeps proxy and netrc environment settings out of the request path.

Remaining risk, before any production use: the unit tests mock DNS and TLS. A real HTTPS check against a host the owner controls is still needed (see §7, decision 8).

## 6. Test mapping

Tests are already written and RED (`ImportError`). Files: `ai/tests/unit/test_url_guard.py`, `ai/tests/unit/test_crawl.py`. No test in these files touches the network.

| Requirement | Test | File |
|---|---|---|
| Plain http and https on default ports accepted | `test_parse_accepts_plain_http_and_https_on_default_ports` (4 cases) | `test_url_guard.py` |
| Non-web schemes refused | `test_parse_rejects_non_web_schemes` (4 cases) | `test_url_guard.py` |
| URL credentials refused | `test_parse_rejects_url_credentials` | `test_url_guard.py` |
| Non-default ports refused | `test_parse_rejects_non_default_ports` (2 cases) | `test_url_guard.py` |
| IP-literal hosts refused | `test_parse_rejects_ip_literal_hosts` (2 cases) | `test_url_guard.py` |
| Missing host refused | `test_parse_rejects_missing_host` | `test_url_guard.py` |
| Canonical form: fragment, tracking params, sorted query | `test_canonical_url_drops_fragment_and_tracking_params_and_sorts_query` | `test_url_guard.py` |
| Canonical form: trailing slash | `test_canonical_url_strips_trailing_slash_except_root` | `test_url_guard.py` |
| Canonical form: default port | `test_canonical_url_drops_default_port` | `test_url_guard.py` |
| Allowlist: exact and subdomains | `test_host_allowed_for_exact_and_subdomains` (4 cases) | `test_url_guard.py` |
| Allowlist: lookalikes and parents refused | `test_host_allowed_refuses_lookalikes_and_parents` (4 cases) | `test_url_guard.py` |
| Empty allowlist refuses all | `test_empty_allowlist_refuses_every_host` | `test_url_guard.py` |
| Allowlist entries must be plain hostnames | `test_allowlist_entries_must_be_plain_registrable_looking_hostnames` (11 cases) | `test_url_guard.py` |
| Allowlist normalised to lowercase | `test_allowlist_entries_are_normalised_to_lowercase` | `test_url_guard.py` |
| Private, loopback, link-local, CGNAT, metadata, mapped, NAT64, 6to4 are not public | `test_blocked_addresses_are_not_public` (14 cases) | `test_url_guard.py` |
| Public addresses allowed, including mapped and NAT64 forms | `test_public_addresses_are_allowed` (4 cases) | `test_url_guard.py` |
| Embedded IPv4 unwrapped | `test_unwrap_maps_embedded_ipv4_back_to_the_ipv4_address` | `test_url_guard.py` |
| Resolution returns public addresses in order | `test_resolve_returns_public_addresses_in_order` | `test_url_guard.py` |
| Any private answer refuses the whole lookup | `test_resolve_refuses_when_any_answer_is_private` | `test_url_guard.py` |
| DNS failure is terminal `dns_failed` | `test_resolve_dns_failure_is_terminal` | `test_url_guard.py` |
| Empty DNS answer is terminal `dns_failed` | `test_resolve_empty_answer_is_terminal` | `test_url_guard.py` |
| Connection goes to the validated IP; `Host` and SNI carry the name | `test_connection_goes_to_the_validated_ip_with_hostname_in_host_and_sni` | `test_crawl.py` |
| DNS rebinding: one resolution per hop, first validated address used | `test_dns_is_resolved_once_per_hop_and_the_first_validated_address_is_used` | `test_crawl.py` |
| Redirect to a foreign domain: skipped, never requested | `test_redirect_to_a_disallowed_domain_is_skipped_and_not_requested` | `test_crawl.py` |
| Redirect to a private host: skipped (refused by the allowlist before DNS) | `test_redirect_to_a_private_address_is_skipped` | `test_crawl.py` |
| Redirect loop: failed page | `test_redirect_chain_longer_than_the_limit_is_a_failed_page` | `test_crawl.py` |
| Same-site redirect followed | `test_redirect_to_the_same_site_is_followed` | `test_crawl.py` |
| Non-HTML refused before the body is read | `test_non_html_is_skipped_before_the_body_is_read` | `test_crawl.py` |
| Body over the cap: skipped | `test_body_over_the_cap_is_skipped` | `test_crawl.py` |
| 404 page: failed, not skipped | `test_http_error_page_is_failed_not_skipped` | `test_crawl.py` |
| 503 page: transient, counted as failed | `test_server_error_on_a_page_is_transient_then_counted_failed` | `test_crawl.py` |
| robots.txt disallow respected | `test_robots_disallow_stops_the_path_being_fetched` | `test_crawl.py` |
| robots 5xx fails closed with a transient error | `test_robots_server_error_fails_closed_with_a_transient_error` | `test_crawl.py` |
| robots 404 allows the crawl | `test_robots_missing_allows_the_crawl` | `test_crawl.py` |
| 1 s delay between page requests to one host | `test_one_second_delay_between_requests_to_the_same_host` | `test_crawl.py` |
| Page limit stops the crawl | `test_page_limit_stops_the_crawl` | `test_crawl.py` |
| Depth limit: no links followed from the deepest page | `test_depth_limit_does_not_follow_links_from_the_deepest_page` | `test_crawl.py` |
| Time budget stops the crawl without raising | `test_time_budget_stops_the_crawl_without_raising` | `test_crawl.py` |
| External, `mailto`, `javascript`, credential and internal links not queued | `test_external_and_unsafe_links_are_not_queued` | `test_crawl.py` |
| Tracking-parameter and fragment duplicates fetched once | `test_duplicate_links_with_tracking_parameters_are_fetched_once` | `test_crawl.py` |
| Refused start URL makes no request | `test_start_url_that_is_not_allowed_is_refused_before_any_request` | `test_crawl.py` |

Honest note on coverage: the private-address test in `test_crawl.py` covers the allowlist refusal of a redirect hop. The DNS-level private refusal is covered in `test_url_guard.py`, where a resolver returns a private answer. A crawl-level test of the DNS refusal needs a host that is allowlisted and resolves privately, which the injected resolver can do. Add it if you want that path tested at crawl level (decision 9).

**Expected after incorporation:** all tests in both files pass; `test_stages.py` and the rest of the AI suite are unchanged (308 passed, 2 skipped before this slice). The counts are projections. Report the actual numbers after incorporation.

## 7. Owner decisions

1. **Approve** this slice, or request changes.
2. **Gate:** confirm the crawl-policy legal review and domain-verification UX (consolidated §10.3), or tell me to hold this slice until both are complete.
3. **Crawl-to-chunk handoff:** choose option A (one `KnowledgeDocument` per page, through a signed Django endpoint) or option B. Needed before the wiring proposal. Recommendation: A.
4. **Allowlist without a public-suffix list.** Entries are exact hostnames; subdomains are included. Consequence: an entry such as `example.co.uk` would also allow `anything.example.co.uk`, and nothing stops the operator from entering a suffix shared by other tenants. Mitigation: domain verification (7.02b) should match the verified host, not a registrable domain. Alternative: add a public-suffix dependency, which is not in the approved stack.
5. **Limits in code or in settings.** `CrawlLimits` holds the consolidated defaults so `config.py` is untouched in this slice. Recommendation: move them to `AI_CRAWL_*` settings in the wiring proposal, so operators can tune them without a code change.
6. **User-Agent contact URL.** Consolidated Slice B asks for an identifying User-Agent with a contact URL. This proposal uses `SharpPaceKnowledgeBot/1.0`. Please provide the contact URL to append.
7. **Network-level egress policy.** Amos guide 11 and consolidated Slice B require a network block as well as code checks (IMDSv2 hop limit 1, RFC1918 egress block). That is Terraform work and needs its own approval (CLAUDE.md §7).
8. **Real HTTPS verification.** The unit tests mock DNS and TLS. Add an opt-in integration test (marker and environment variable, as in the existing HNSW gate) against a host you control, to confirm the pinned connection and certificate check end to end?
9. **Crawl-level DNS-private test** (see the note in §6). Add it to `test_crawl.py`?
10. **Robots fail-closed and delay rules.** A refused robots fetch disallows the whole crawl; the per-host delay skips robots and the first page of each host. Confirm both.

## 8. Files

### 8.1 `ai/src/modules/knowledge/ingestion/url_guard.py` — new file, full

```python
"""Website URL policy, domain allowlist and address classification (Task 7.02, Slice B).

Every outbound website request passes through this module. The rules are fail-closed:

- http and https only; no URL credentials; ports 80 and 443 only, matching the scheme.
- IP-literal hosts are refused. The allowlist is by name, so an address cannot be
  used to skip it.
- The host must equal an allowlisted domain or be a subdomain of one. Matching is
  on whole labels, so `evilshop.example.com` does not match `shop.example.com`.
- Every address a name resolves to must be public. If any answer is private, the
  whole lookup is refused, so a rebinding host cannot choose the private answer.

No public-suffix list is used (it is not in the approved stack). An allowlist entry
must therefore be the site's own hostname, never a registrable domain shared by
other tenants.

Nothing here performs a website request. The fetcher in crawl.py connects to an
address returned by resolve_public_addresses.
"""

from __future__ import annotations

import asyncio
import ipaddress
import re
import socket
from collections.abc import Awaitable, Callable, Sequence
from urllib.parse import parse_qsl, urlencode

import httpx

from src.modules.knowledge.ingestion.errors import (
    IngestionSecurityError,
    TerminalIngestionError,
)

IPAddress = ipaddress.IPv4Address | ipaddress.IPv6Address
Resolver = Callable[[str, int], Awaitable[Sequence[str]]]

DEFAULT_PORTS: dict[str, int] = {"http": 80, "https": 443}
_TRACKING_PARAMS = frozenset({"fbclid", "gclid"})
_TRACKING_PREFIXES = ("utm_",)
_NAT64_PREFIX = ipaddress.IPv6Network("64:ff9b::/96")
_SIXTOFOUR_PREFIX = ipaddress.IPv6Network("2002::/16")
_CGNAT = ipaddress.IPv4Network("100.64.0.0/10")
_LABEL = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")


class UnsafeUrlError(IngestionSecurityError):
    """A URL, redirect, link or address is outside the website policy. Never retried."""

    error_code = "unsafe_url"


class DnsResolutionError(TerminalIngestionError):
    """The host does not resolve to a usable address. Terminal in this slice."""

    error_code = "dns_failed"


def _is_ip_literal(text: str) -> bool:
    try:
        ipaddress.ip_address(text.strip("[]"))
    except ValueError:
        return False
    return True


def parse_url(raw: str) -> httpx.URL:
    """Parse a URL and check it against the scheme, credential, port and host rules."""
    try:
        url = httpx.URL(raw.strip())
    except (httpx.InvalidURL, TypeError, ValueError) as exc:
        raise UnsafeUrlError("url is not parseable") from exc
    if url.scheme not in DEFAULT_PORTS:
        raise UnsafeUrlError("scheme is not http or https")
    if "@" in url.authority:
        raise UnsafeUrlError("url credentials are not allowed")
    host = (url.host or "").lower().rstrip(".")
    if not host:
        raise UnsafeUrlError("url has no host")
    if _is_ip_literal(host):
        raise UnsafeUrlError("ip literal hosts are not allowed")
    if url.port is not None and url.port != DEFAULT_PORTS[url.scheme]:
        raise UnsafeUrlError("only the default ports are allowed")
    return url


def canonical_url(url: httpx.URL) -> str:
    """Canonical form used for de-duplication and for the page URL stored with a page."""
    scheme = url.scheme.lower()
    host = (url.host or "").lower().rstrip(".")
    netloc = host if url.port in (None, DEFAULT_PORTS[scheme]) else f"{host}:{url.port}"
    path = url.raw_path.decode("ascii").split("?", 1)[0] or "/"
    if len(path) > 1:
        path = path.rstrip("/") or "/"
    raw_query = url.raw_path.decode("ascii").partition("?")[2]
    pairs = [
        (key, value)
        for key, value in parse_qsl(raw_query, keep_blank_values=True)
        if key not in _TRACKING_PARAMS and not key.startswith(_TRACKING_PREFIXES)
    ]
    query = urlencode(sorted(pairs))
    return f"{scheme}://{netloc}{path}" + (f"?{query}" if query else "")


def _is_plain_domain(name: str) -> bool:
    if not name or len(name) > 253 or _is_ip_literal(name):
        return False
    labels = name.split(".")
    return len(labels) >= 2 and all(_LABEL.match(label) for label in labels)


def validate_allowlist(domains: Sequence[str]) -> tuple[str, ...]:
    """Normalise allowlist entries. Entries must be plain hostnames, never patterns."""
    cleaned: list[str] = []
    for entry in domains:
        name = entry.strip().lower().rstrip(".")
        if not _is_plain_domain(name):
            raise UnsafeUrlError("allowlist entries must be plain hostnames")
        cleaned.append(name)
    return tuple(cleaned)


def host_allowed(host: str, allowed_domains: Sequence[str]) -> bool:
    """True when host equals an allowlisted domain or is a subdomain of one."""
    name = host.lower().rstrip(".")
    return any(name == domain or name.endswith("." + domain) for domain in allowed_domains)


def unwrap_address(address: IPAddress) -> IPAddress:
    """Return the IPv4 address embedded in an IPv4-mapped, NAT64 or 6to4 IPv6 address."""
    if isinstance(address, ipaddress.IPv6Address):
        if address.ipv4_mapped is not None:
            return address.ipv4_mapped
        if address in _NAT64_PREFIX:
            return ipaddress.IPv4Address(int(address) & 0xFFFFFFFF)
        if address in _SIXTOFOUR_PREFIX and address.sixtofour is not None:
            return address.sixtofour
    return address


def is_public_address(address: IPAddress) -> bool:
    """True only for a globally routable address, after unwrapping embedded IPv4."""
    inner = unwrap_address(address)
    if inner.is_multicast or inner.is_unspecified:
        return False
    if inner.version == 4 and inner in _CGNAT:
        return False
    return inner.is_global and not inner.is_private


async def _system_resolver(host: str, port: int) -> Sequence[str]:
    loop = asyncio.get_running_loop()
    infos = await loop.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return [str(info[4][0]) for info in infos]


async def resolve_public_addresses(
    host: str, port: int, *, resolver: Resolver | None = None
) -> list[IPAddress]:
    """Resolve host and return its addresses, all of which must be public.

    Any private answer refuses the whole lookup, so the caller cannot be handed a
    mix of public and private addresses to choose from.
    """
    lookup = resolver or _system_resolver
    try:
        answers = await lookup(host, port)
    except OSError as exc:
        raise DnsResolutionError("name resolution failed") from exc
    addresses: list[IPAddress] = []
    for answer in answers:
        try:
            addresses.append(ipaddress.ip_address(str(answer).split("%", 1)[0]))
        except ValueError as exc:
            raise DnsResolutionError("resolver returned an unparseable address") from exc
    if not addresses:
        raise DnsResolutionError("name did not resolve")
    if not all(is_public_address(address) for address in addresses):
        raise UnsafeUrlError("name resolves to a non-public address")
    return addresses
```

### 8.2 `ai/src/modules/knowledge/ingestion/crawl.py` — new file, full

```python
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
    """Policy skip of one page: wrong content type, over the size cap, or a refused hop."""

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
    content_type = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if status != 200:
        return FetchOutcome(
            final_url=str(final_url), status_code=status, content_type=content_type, body=b""
        )
    if not accept(content_type):
        raise PageSkipped("content type not accepted")
    body = bytearray()
    async for chunk in response.aiter_bytes():
        body.extend(chunk)
        if len(body) > max_bytes:
            raise PageSkipped("body exceeds the size cap")
    return FetchOutcome(
        final_url=str(final_url), status_code=200, content_type=content_type, body=bytes(body)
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
            addresses = await resolve_public_addresses(host, port, resolver=self._resolver)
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
    """Resolve a link against the page it came from. None when it is unsafe or unparseable."""
    try:
        return canonical_url(parse_url(str(httpx.URL(base).join(href.strip()))))
    except (IngestionSecurityError, httpx.InvalidURL, ValueError):
        return None


def _is_html(content_type: str) -> bool:
    return content_type in _HTML_TYPES


async def _load_robots(
    fetcher: PinnedFetcher, start: httpx.URL, allowed: Sequence[str]
) -> RobotFileParser:
    robots_url = f"{start.scheme}://{start.authority}/robots.txt"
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
```

## 9. Dependencies and database impact
- **Dependencies:** none added. `httpx` is already pinned (`ai/requirements/base.txt`, `httpx==0.29.0`). Everything else is standard library.
- **Database:** none. No migration. Nothing is stored.
- **Configuration:** none changed. Limits are `CrawlLimits` defaults (owner decision 5).

## 10. Deviations from the approved plan
- The allowlist is exact host plus subdomains, not a registrable-domain match (no public-suffix list in the approved stack). Raised as owner decision 4.
- `trust_env=False` on the crawl client is an addition, so that proxy environment variables cannot move a request away from the validated address. Recorded in §3.
- The robots fetch and the first page of each host are not delayed (consolidated §7 asks for a delay "per host" without saying how it applies to the first request). Raised as owner decision 10.

AWAITING PROJECT-OWNER APPROVAL — DO NOT IMPLEMENT DIRECTLY IN IDE.
