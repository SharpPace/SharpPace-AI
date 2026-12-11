"""Active probing: fetch each agent's signed descriptor and reconcile the catalogue.

The catalogue (deployment config) is the authority. A descriptor can only *narrow* what
an agent is trusted with: capabilities it fails to advertise are dropped (degraded,
``capability_drift``), capabilities it advertises beyond the catalogue are ignored.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable, Mapping

import httpx
from agent_contracts.v1 import (
    AGENT_DESCRIPTOR_PATH,
    SUPPORTED_CONTRACT_VERSIONS,
    AgentDescriptor,
)
from pydantic import ValidationError

from src.infrastructure.logging import log_event
from src.modules.agent_registry.registry import AgentEntry, AgentRegistry
from src.modules.orchestration.signed_client import (
    AgentInvocationError,
    SignedAgentClient,
)

logger = logging.getLogger("planner.registry")
PROBE_TIMEOUT_SECONDS = 3.0


class AgentProber:
    def __init__(
        self,
        *,
        client: httpx.AsyncClient,
        signing_keys: Mapping[str, str],
        signing_key_id: str,
        max_response_bytes: int,
        registry: AgentRegistry,
        clock_ms: Callable[[], int] = lambda: int(time.time() * 1000),
        clock_seconds: Callable[[], int] = lambda: int(time.time()),
        timeout_seconds: float = PROBE_TIMEOUT_SECONDS,
    ) -> None:
        self._transport = SignedAgentClient(
            client=client,
            signing_keys=signing_keys,
            signing_key_id=signing_key_id,
            max_response_bytes=max_response_bytes,
            clock_seconds=clock_seconds,
        )
        self._registry = registry
        self._clock_ms = clock_ms
        self._timeout = timeout_seconds

    async def probe_all(self) -> None:
        for entry in self._registry.entries():
            if entry.enabled:
                await self.probe(entry.agent_id)

    async def probe(self, agent_id: str) -> None:
        entry = self._registry.get(agent_id)
        if entry is None:
            return
        try:
            raw = await self._transport.call(
                entry,
                method="GET",
                path=AGENT_DESCRIPTOR_PATH,
                body=b"",
                timeout_seconds=self._timeout,
            )
        except AgentInvocationError as exc:
            if exc.code == "agent_invalid_response":  # over the size cap
                self._unhealthy(entry, "descriptor_invalid")
            else:
                self._registry.record_check_failure(
                    entry.agent_id, exc.code, checked_ms=self._clock_ms()
                )
                log_event(
                    logger, "probe_failed", agent_id=entry.agent_id, code=exc.code
                )
            return
        self._reconcile(entry, raw)

    def _unhealthy(self, entry: AgentEntry, code: str) -> None:
        self._registry.record_descriptor(
            entry.agent_id,
            state="unhealthy",
            error_code=code,
            effective=None,
            checked_ms=self._clock_ms(),
        )
        log_event(logger, "probe_unhealthy", agent_id=entry.agent_id, code=code)

    def _reconcile(self, entry: AgentEntry, raw: bytes) -> None:
        try:
            descriptor = AgentDescriptor.model_validate(json.loads(raw))
        except (ValueError, ValidationError):
            self._unhealthy(entry, "descriptor_invalid")
            return
        if descriptor.agent_id != entry.agent_id:
            self._unhealthy(entry, "descriptor_mismatch")
            return
        if (
            descriptor.contract_version not in SUPPORTED_CONTRACT_VERSIONS
            or entry.contract_version not in descriptor.supported_contract_versions
        ):
            self._unhealthy(entry, "unsupported_contract")
            return

        effective = entry.declared_capabilities & frozenset(
            descriptor.declared_capabilities
        )
        drifted = effective != entry.declared_capabilities
        self._registry.record_descriptor(
            entry.agent_id,
            state="degraded" if drifted else "healthy",
            error_code="capability_drift" if drifted else None,
            effective=effective,
            checked_ms=self._clock_ms(),
        )
        if drifted:
            log_event(
                logger,
                "probe_degraded",
                agent_id=entry.agent_id,
                code="capability_drift",
            )
