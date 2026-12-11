"""Website URL policy and address classification (Task 7.02, Slice B.1).

RED until the owner incorporates task-7.02-proposal.md: the module
src.modules.knowledge.ingestion.url_guard does not exist yet, so collection
fails with ModuleNotFoundError. Nothing here touches the network; DNS is
replaced by an injected resolver.
"""

from __future__ import annotations

import ipaddress

import pytest

from src.modules.knowledge.ingestion import url_guard as ug
from src.modules.knowledge.ingestion.errors import (
    IngestionSecurityError,
    TerminalIngestionError,
)

# --- URL parsing (httpx.URL) -------------------------------------------------


@pytest.mark.parametrize(
    "raw",
    [
        "https://shop.example.com/",
        "http://shop.example.com/help?id=3",
        "https://shop.example.com:443/a",
        "http://shop.example.com:80/a",
    ],
)
def test_parse_accepts_plain_http_and_https_on_default_ports(raw):
    url = ug.parse_url(raw)
    assert url.scheme in ("http", "https")


@pytest.mark.parametrize(
    "raw",
    [
        "ftp://shop.example.com/",
        "file:///etc/passwd",
        "javascript:alert(1)",
        "mailto:owner@shop.example.com",
    ],
)
def test_parse_rejects_non_web_schemes(raw):
    with pytest.raises(IngestionSecurityError):
        ug.parse_url(raw)


def test_parse_rejects_url_credentials():
    with pytest.raises(IngestionSecurityError):
        ug.parse_url("https://user:secret@shop.example.com/")


@pytest.mark.parametrize(
    "raw", ["https://shop.example.com:8443/", "http://shop.example.com:8080/"]
)
def test_parse_rejects_non_default_ports(raw):
    with pytest.raises(IngestionSecurityError):
        ug.parse_url(raw)


@pytest.mark.parametrize(
    "raw", ["https://93.184.216.34/", "https://[2606:2800:220:1::1]/"]
)
def test_parse_rejects_ip_literal_hosts(raw):
    """IP literals skip the domain allowlist entirely, so they are refused outright."""
    with pytest.raises(IngestionSecurityError):
        ug.parse_url(raw)


def test_parse_rejects_missing_host():
    with pytest.raises(IngestionSecurityError):
        ug.parse_url("https:///path-only")


# --- Canonical form ----------------------------------------------------------


def test_canonical_url_drops_fragment_and_tracking_params_and_sorts_query():
    raw = "HTTPS://Shop.Example.com/Catalogue/?utm_source=x&b=2&a=1&fbclid=abc&gclid=z#top"
    assert (
        ug.canonical_url(ug.parse_url(raw))
        == "https://shop.example.com/Catalogue?a=1&b=2"
    )


def test_canonical_url_strips_trailing_slash_except_root():
    assert ug.canonical_url(ug.parse_url("https://shop.example.com/help/")) == (
        "https://shop.example.com/help"
    )
    assert ug.canonical_url(ug.parse_url("https://shop.example.com/")) == (
        "https://shop.example.com/"
    )


def test_canonical_url_drops_default_port():
    assert ug.canonical_url(ug.parse_url("https://shop.example.com:443/a")) == (
        "https://shop.example.com/a"
    )


# --- Domain allowlist --------------------------------------------------------


@pytest.mark.parametrize(
    "host",
    [
        "shop.example.com",
        "SHOP.example.com",
        "shop.example.com.",
        "a.b.shop.example.com",
    ],
)
def test_host_allowed_for_exact_and_subdomains(host):
    assert ug.host_allowed(host, ["shop.example.com"]) is True


@pytest.mark.parametrize(
    "host",
    [
        "evilshop.example.com",
        "shop.example.com.evil.net",
        "example.com",
        "shop-example.com",
    ],
)
def test_host_allowed_refuses_lookalikes_and_parents(host):
    assert ug.host_allowed(host, ["shop.example.com"]) is False


def test_empty_allowlist_refuses_every_host():
    assert ug.host_allowed("shop.example.com", []) is False


@pytest.mark.parametrize(
    "entry",
    [
        "*",
        "*.example.com",
        "com",
        "localhost",
        "http://shop.example.com",
        "shop.example.com/x",
        "shop.example.com:443",
        "10.0.0.1",
        "",
        "example",
    ],
)
def test_allowlist_entries_must_be_plain_registrable_looking_hostnames(entry):
    with pytest.raises(IngestionSecurityError):
        ug.validate_allowlist([entry])


def test_allowlist_entries_are_normalised_to_lowercase():
    assert ug.validate_allowlist(["Shop.Example.com"]) == ("shop.example.com",)


# --- Address classification --------------------------------------------------

BLOCKED_ADDRESSES = [
    "127.0.0.1",
    "10.0.0.1",
    "172.16.0.1",
    "192.168.1.1",
    "169.254.169.254",  # cloud metadata
    "100.64.0.1",  # carrier-grade NAT
    "0.0.0.0",  # noqa: S104 - test input the guard must refuse
    "224.0.0.1",  # multicast
    "::1",
    "fe80::1",
    "fc00::1",
    "::ffff:10.0.0.1",  # IPv4-mapped private
    "64:ff9b::a00:1",  # NAT64 of 10.0.0.1
    "2002:a00:1::",  # 6to4 of 10.0.0.1
]

ALLOWED_ADDRESSES = [
    "93.184.216.34",
    "2606:2800:220:1::1",
    "::ffff:93.184.216.34",  # IPv4-mapped public
    "64:ff9b::5db8:d822",  # NAT64 of 93.184.216.34
]


@pytest.mark.parametrize("address", BLOCKED_ADDRESSES)
def test_blocked_addresses_are_not_public(address):
    assert ug.is_public_address(ipaddress.ip_address(address)) is False


@pytest.mark.parametrize("address", ALLOWED_ADDRESSES)
def test_public_addresses_are_allowed(address):
    assert ug.is_public_address(ipaddress.ip_address(address)) is True


def test_unwrap_maps_embedded_ipv4_back_to_the_ipv4_address():
    assert ug.unwrap_address(
        ipaddress.ip_address("::ffff:10.0.0.1")
    ) == ipaddress.ip_address("10.0.0.1")
    assert ug.unwrap_address(
        ipaddress.ip_address("64:ff9b::a00:1")
    ) == ipaddress.ip_address("10.0.0.1")


# --- Resolution (injected resolver, no network) -----------------------------


async def test_resolve_returns_public_addresses_in_order():
    async def resolver(host, port):
        return ["93.184.216.34", "2606:2800:220:1::1"]

    addresses = await ug.resolve_public_addresses(
        "shop.example.com", 443, resolver=resolver
    )
    assert [str(a) for a in addresses] == ["93.184.216.34", "2606:2800:220:1::1"]


async def test_resolve_refuses_when_any_answer_is_private():
    """Mixed answers are refused, not filtered, so a rebinding host cannot pick the
    private one."""

    async def resolver(host, port):
        return ["93.184.216.34", "10.0.0.5"]

    with pytest.raises(IngestionSecurityError):
        await ug.resolve_public_addresses("shop.example.com", 443, resolver=resolver)


async def test_resolve_dns_failure_is_terminal():
    async def resolver(host, port):
        raise OSError("name not known")

    with pytest.raises(TerminalIngestionError) as excinfo:
        await ug.resolve_public_addresses("nowhere.example.com", 443, resolver=resolver)
    assert excinfo.value.error_code == "dns_failed"


async def test_resolve_empty_answer_is_terminal():
    async def resolver(host, port):
        return []

    with pytest.raises(TerminalIngestionError) as excinfo:
        await ug.resolve_public_addresses("nowhere.example.com", 443, resolver=resolver)
    assert excinfo.value.error_code == "dns_failed"
