"""Redis-backed NonceStore for the internal auth, built on the shared package.

The atomic ``SET NX EX`` logic and the fail-closed ``NonceStoreUnavailableError`` live
in ``agent_contracts.replay`` (one implementation for every service). This subclass
only adds the ``from_url`` constructor the service uses.
"""

from __future__ import annotations

import redis
from agent_contracts.replay import NonceStoreUnavailableError
from agent_contracts.replay import RedisNonceStore as _SharedRedisNonceStore

__all__ = ["NonceStoreUnavailableError", "RedisNonceStore"]


class RedisNonceStore(_SharedRedisNonceStore):
    @classmethod
    def from_url(cls, url: str, *, key_prefix: str = "nonce") -> RedisNonceStore:
        return cls(redis.Redis.from_url(url), key_prefix=key_prefix)
