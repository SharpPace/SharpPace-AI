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
    if url.userinfo:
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
    """Canonical form used for de-duplication and for the page URL stored with a
    page."""
    scheme = url.scheme.lower()
    host = (url.host or "").lower().rstrip(".")
    netloc = host if url.port in (None, DEFAULT_PORTS[scheme]) else f"{host}:{url.port}"
    path = url.raw_path.decode("ascii").split("?", 1)[0] or "/"
    if len(path) > 1:
        path = path.rstrip("/") or "/"
    raw_query = url.query.decode("ascii")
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
    return any(
        name == domain or name.endswith("." + domain) for domain in allowed_domains
    )


def unwrap_address(address: IPAddress) -> IPAddress:
    """Return the IPv4 address embedded in an IPv4-mapped, NAT64 or 6to4 IPv6
    address."""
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
            raise DnsResolutionError(
                "resolver returned an unparseable address"
            ) from exc
    if not addresses:
        raise DnsResolutionError("name did not resolve")
    if not all(is_public_address(address) for address in addresses):
        raise UnsafeUrlError("name resolves to a non-public address")
    return addresses
