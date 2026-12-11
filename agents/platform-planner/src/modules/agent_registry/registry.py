"""Validated, immutable deployment catalogue of specialist agents (Task 8.03).

The registry says where an agent lives, what it declares it can use and whether it is
currently fit to receive work. It is not an authorisation source: Django's signed
context decides what an organisation may use. Entries are validated once at
construction and the registry cannot add or change one afterwards, so a request can
never alter it.
"""

from __future__ import annotations

import ipaddress
from dataclasses import dataclass, replace
from urllib.parse import urlsplit

from agent_contracts.v1 import SUPPORTED_CONTRACT_VERSIONS, CatalogueEntry
from agent_contracts.v1.types import AgentId, Capability
from pydantic import TypeAdapter, ValidationError

from src.infrastructure.config import Settings
from src.modules.agent_registry.health import AgentHealthTracker

SUPPORT_AGENT_ID = "customer-support-agent"
SUPPORT_AGENT_CAPABILITIES = frozenset(
    {
        "knowledge.view",
        "tools.get_product_information",
        "tools.get_order_status",
        "tools.create_support_ticket",
    }
)
PLANNER_AGENT_ID = "platform-planner"
MAX_AGENTS = 10
MAX_DECLARED_CAPABILITIES = 64
_METADATA_V6 = ipaddress.ip_address("fd00:ec2::254")

_agent_id = TypeAdapter(AgentId)
_capability = TypeAdapter(Capability)


class InvalidAgentEntryError(ValueError):
    """A catalogue entry is malformed or unsafe. Raised at startup only."""


@dataclass(frozen=True)
class AgentEntry:
    agent_id: str
    base_url: str
    enabled: bool
    declared_capabilities: frozenset[str]
    contract_version: str = "1.0"


def _check_host(host: str, *, environment: str) -> None:
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return  # a DNS name; resolved by the container network, not by us
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        address = address.ipv4_mapped
    if (
        address.is_link_local
        or address.is_multicast
        or address.is_unspecified
        or address == _METADATA_V6
    ):
        raise InvalidAgentEntryError("agent host address is not allowed")
    if address.is_loopback and environment != "dev":
        raise InvalidAgentEntryError("loopback agent hosts are allowed only in dev")


def _normalise_url(url: str, *, environment: str) -> str:
    if any(ord(c) <= 32 or ord(c) == 127 for c in url):
        raise InvalidAgentEntryError(
            "agent URL contains whitespace or control characters"
        )
    try:
        parts = urlsplit(url)
        host = parts.hostname
        parts.port  # noqa: B018 - raises ValueError for an invalid port
    except ValueError as exc:
        raise InvalidAgentEntryError("agent URL is malformed") from exc
    if parts.scheme not in {"http", "https"}:
        raise InvalidAgentEntryError("agent URL must be http or https")
    if environment == "prod" and parts.scheme != "https":
        raise InvalidAgentEntryError("agent URL must be https in production")
    if not host:
        raise InvalidAgentEntryError("agent URL needs a host")
    if parts.username is not None or parts.password is not None:
        raise InvalidAgentEntryError("agent URL must not contain credentials")
    if parts.path not in ("", "/") or parts.query or parts.fragment:
        raise InvalidAgentEntryError("agent URL must be a bare origin")
    _check_host(host, environment=environment)
    return url.rstrip("/")


def _validate(entry: AgentEntry, *, environment: str) -> AgentEntry:
    try:
        _agent_id.validate_python(entry.agent_id)
        for capability in entry.declared_capabilities:
            _capability.validate_python(capability)
    except ValidationError as exc:
        raise InvalidAgentEntryError("agent id or capability is malformed") from exc
    if entry.agent_id == PLANNER_AGENT_ID:
        raise InvalidAgentEntryError("agent id is reserved")
    if len(entry.declared_capabilities) > MAX_DECLARED_CAPABILITIES:
        raise InvalidAgentEntryError("too many declared capabilities")
    if entry.contract_version not in SUPPORTED_CONTRACT_VERSIONS:
        raise InvalidAgentEntryError("unsupported contract version")
    base_url = _normalise_url(entry.base_url, environment=environment)
    return entry if base_url == entry.base_url else replace(entry, base_url=base_url)


class AgentRegistry:
    def __init__(
        self,
        entries: list[AgentEntry],
        *,
        health: AgentHealthTracker | None = None,
        environment: str = "dev",
    ) -> None:
        if len(entries) > MAX_AGENTS:
            raise InvalidAgentEntryError("too many agents")
        self._entries: dict[str, AgentEntry] = {}
        for entry in entries:
            if entry.agent_id in self._entries:
                raise InvalidAgentEntryError(f"duplicate agent id: {entry.agent_id}")
            self._entries[entry.agent_id] = _validate(entry, environment=environment)
        self._health = health or AgentHealthTracker()

    def get(self, agent_id: str) -> AgentEntry | None:
        return self._entries.get(agent_id)

    def entries(self) -> list[AgentEntry]:
        return [self._entries[agent_id] for agent_id in sorted(self._entries)]

    def available(self, agent_id: str) -> AgentEntry | None:
        """The entry if registered, enabled and fit for work, else None.

        Not fit: the circuit breaker is open or the last descriptor probe was unhealthy.
        """
        entry = self._entries.get(agent_id)
        if entry is None or not entry.enabled:
            return None
        snapshot = self._health.snapshot(agent_id)
        if snapshot.breaker_open or snapshot.probe_state == "unhealthy":
            return None
        return entry

    def effective_capabilities(self, agent_id: str) -> frozenset[str]:
        """Declared capabilities narrowed by the last probe; never wider."""
        entry = self._entries[agent_id]
        advertised = self._health.snapshot(agent_id).probe_effective
        if advertised is None:
            return entry.declared_capabilities
        return entry.declared_capabilities & advertised

    def record_outcome(self, agent_id: str, code: str | None) -> None:
        """Feed a delegation outcome to the breaker: ``None`` is success."""
        if agent_id not in self._entries:
            return
        if code is None:
            self._health.record_success(agent_id)
        else:
            self._health.record_failure(agent_id, code)

    def record_check_failure(
        self, agent_id: str, code: str, *, checked_ms: int
    ) -> None:
        self.record_outcome(agent_id, code)
        self._health.mark_checked(agent_id, checked_ms)

    def record_descriptor(
        self,
        agent_id: str,
        *,
        state: str,
        error_code: str | None,
        effective: frozenset[str] | None,
        checked_ms: int,
    ) -> None:
        if agent_id not in self._entries:
            return
        if state in {"healthy", "degraded"}:
            self._health.record_success(agent_id)  # a good descriptor closes it
        self._health.record_probe(
            agent_id,
            state=state,
            error_code=error_code,
            effective=effective,
            checked_ms=checked_ms,
        )

    def describe(self, *, now_ms: int | None = None) -> list[CatalogueEntry]:
        """Safe view for Django: no URLs, no secrets. ``now_ms`` is accepted so callers
        can pin a clock; state comes from the health tracker's own clock."""
        described: list[CatalogueEntry] = []
        for agent_id in sorted(self._entries):
            entry = self._entries[agent_id]
            snapshot = self._health.snapshot(agent_id)
            if not entry.enabled:
                state = "disabled"
            elif snapshot.breaker_open:
                state = "unhealthy"
            else:
                state = snapshot.probe_state or "unknown"
            described.append(
                CatalogueEntry(
                    agent_id=agent_id,
                    enabled=entry.enabled,
                    state=state,
                    contract_version=entry.contract_version,
                    declared_capabilities=sorted(entry.declared_capabilities),
                    effective_capabilities=sorted(
                        self.effective_capabilities(agent_id)
                    ),
                    last_checked_epoch_ms=snapshot.last_checked_ms,
                    last_error_code=snapshot.last_error_code,
                )
            )
        return described

    @classmethod
    def from_settings(
        cls, settings: Settings, *, health: AgentHealthTracker | None = None
    ) -> AgentRegistry:
        entries = [
            AgentEntry(
                agent_id=SUPPORT_AGENT_ID,
                base_url=settings.customer_support_agent_url,
                enabled=settings.customer_support_agent_enabled,
                declared_capabilities=SUPPORT_AGENT_CAPABILITIES,
            )
        ]
        entries += [
            AgentEntry(
                agent_id=extra.agent_id,
                base_url=extra.base_url,
                enabled=extra.enabled,
                declared_capabilities=frozenset(extra.declared_capabilities),
                contract_version=extra.contract_version,
            )
            for extra in settings.additional_agents
        ]
        return cls(entries, health=health, environment=settings.planner_environment)
