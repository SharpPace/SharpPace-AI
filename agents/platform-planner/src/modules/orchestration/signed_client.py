"""Hop 2 transport: one signed, bounded call to a specialist agent.

Shared by the invoker (``POST`` invoke) and the prober (``GET`` descriptor) so signing,
redirect handling, the response-size cap and the error mapping exist exactly once. The
agent's response body is never copied into an error, redirects are not followed and no
ambient credentials are forwarded.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable, Mapping

import httpx
from agent_contracts.signing import (
    KEY_ID_HEADER,
    NONCE_HEADER,
    SIGNATURE_HEADER,
    TIMESTAMP_HEADER,
    sign_request,
)

from src.modules.agent_registry.registry import AgentEntry

CONNECT_TIMEOUT_SECONDS = 3.0


class AgentInvocationError(Exception):
    """A call to an agent failed. ``code`` is a safe token and the only message."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class SignedAgentClient:
    def __init__(
        self,
        *,
        client: httpx.AsyncClient,
        signing_keys: Mapping[str, str],
        signing_key_id: str,
        max_response_bytes: int,
        clock_seconds: Callable[[], int] = lambda: int(time.time()),
    ) -> None:
        if signing_key_id not in signing_keys:
            raise ValueError("signing key id is not an active key")
        self._client = client
        self._keys = dict(signing_keys)
        self._key_id = signing_key_id
        self._max_bytes = max_response_bytes
        self._clock_seconds = clock_seconds

    async def call(
        self,
        entry: AgentEntry,
        *,
        method: str,
        path: str,
        body: bytes,
        timeout_seconds: float,
    ) -> bytes:
        timestamp = self._clock_seconds()
        nonce = uuid.uuid4().hex
        headers = {
            KEY_ID_HEADER: self._key_id,
            TIMESTAMP_HEADER: str(timestamp),
            NONCE_HEADER: nonce,
            SIGNATURE_HEADER: sign_request(
                secret=self._keys[self._key_id],
                method=method,
                path=path,
                timestamp=timestamp,
                nonce=nonce,
                body=body,
            ),
        }
        if body:
            headers["content-type"] = "application/json"
        timeout = httpx.Timeout(
            timeout_seconds, connect=min(timeout_seconds, CONNECT_TIMEOUT_SECONDS)
        )
        try:
            return await self._send(entry, method, path, body, headers, timeout)
        except httpx.TimeoutException as exc:
            raise AgentInvocationError("agent_timeout") from exc
        except httpx.HTTPError as exc:
            raise AgentInvocationError("agent_unavailable") from exc

    async def _send(
        self,
        entry: AgentEntry,
        method: str,
        path: str,
        body: bytes,
        headers: dict[str, str],
        timeout: httpx.Timeout,
    ) -> bytes:
        async with self._client.stream(
            method,
            f"{entry.base_url}{path}",
            content=body or None,
            headers=headers,
            timeout=timeout,
            follow_redirects=False,
        ) as response:
            if response.status_code != 200:
                raise AgentInvocationError("agent_error")
            received = bytearray()
            async for chunk in response.aiter_bytes():
                received.extend(chunk)
                if len(received) > self._max_bytes:
                    raise AgentInvocationError("agent_invalid_response")
            return bytes(received)
