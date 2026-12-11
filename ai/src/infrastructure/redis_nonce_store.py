"""Redis-backed NonceStore for the Phase 6 internal auth (Option A, owner-confirmed).

Implements the NonceStore protocol from src.infrastructure.internal_auth, so the
API and every worker share one replay window. The Phase 6 module is unchanged.

Atomicity: SET with NX and EX records a nonce only if it is absent, in one
command. Exactly one request can record a given nonce.

Fail closed: if Redis is unreachable, NonceStoreUnavailableError is raised. It
is not an InternalAuthError, so the request is rejected and never accepted
unchecked.
"""

from __future__ import annotations

import redis


class NonceStoreUnavailableError(Exception):
    """The replay store could not be reached. The request must be rejected."""


class RedisNonceStore:
    def __init__(self, client: redis.Redis, *, key_prefix: str = "nonce") -> None:
        if not key_prefix:
            raise ValueError("key_prefix must not be empty")
        self._client = client
        self._prefix = key_prefix

    @classmethod
    def from_url(cls, url: str, *, key_prefix: str = "nonce") -> RedisNonceStore:
        return cls(redis.Redis.from_url(url), key_prefix=key_prefix)

    def check_and_record(self, nonce: str, *, now: int, ttl_seconds: int) -> bool:
        """Return True if the nonce was fresh and is now recorded; False on replay."""
        if ttl_seconds < 1:
            raise ValueError("ttl_seconds must be at least 1")
        try:
            recorded = self._client.set(
                f"{self._prefix}:{nonce}", "1", ex=ttl_seconds, nx=True
            )
        except redis.RedisError as exc:
            raise NonceStoreUnavailableError("nonce store unavailable") from exc
        return bool(recorded)
