"""Single-use nonce stores for replay protection of signed internal requests.

``RedisNonceStore`` accepts any client with ``set(name, value, ex=, nx=)`` (redis-py
satisfies it), so this package does not import redis. Both stores fail closed: a full
in-memory store or an unreachable Redis refuses the request rather than accepting it
unchecked.
"""

from __future__ import annotations

import threading
from typing import Any, Protocol, runtime_checkable


class NonceStoreUnavailableError(Exception):
    """The replay store could not be reached. The request must be rejected."""


@runtime_checkable
class NonceStore(Protocol):
    def check_and_record(self, nonce: str, *, now: int, ttl_seconds: int) -> bool:
        """Return True if the nonce was fresh and is now recorded; False on replay."""
        ...


class InMemoryNonceStore:
    """Bounded thread-safe store with lazy TTL eviction (dev and single-process use)."""

    def __init__(self, max_entries: int = 10_000) -> None:
        self._lock = threading.Lock()
        self._entries: dict[str, int] = {}
        self._max_entries = max_entries

    def check_and_record(self, nonce: str, *, now: int, ttl_seconds: int) -> bool:
        with self._lock:
            for key in [k for k, exp in self._entries.items() if exp <= now]:
                del self._entries[key]
            if nonce in self._entries:
                return False
            if len(self._entries) >= self._max_entries:
                # Fail closed: never forget a live nonce to make room.
                return False
            self._entries[nonce] = now + ttl_seconds
            return True


class RedisNonceStore:
    """Atomic ``SET key 1 NX EX ttl``: exactly one request can record a nonce."""

    def __init__(self, client: Any, *, key_prefix: str = "nonce") -> None:
        if not key_prefix:
            raise ValueError("key_prefix must not be empty")
        self._client = client
        self._prefix = key_prefix

    def check_and_record(self, nonce: str, *, now: int, ttl_seconds: int) -> bool:
        if ttl_seconds < 1:
            raise ValueError("ttl_seconds must be at least 1")
        try:
            recorded = self._client.set(
                f"{self._prefix}:{nonce}", "1", ex=ttl_seconds, nx=True
            )
        except Exception as exc:  # any client error: fail closed
            raise NonceStoreUnavailableError("nonce store unavailable") from exc
        return bool(recorded)
