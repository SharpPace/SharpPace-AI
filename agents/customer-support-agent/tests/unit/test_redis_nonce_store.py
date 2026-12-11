"""Task 7.01 — Redis-backed replay store (Appendix D.4 / D.7).

The API and every worker share one replay window through Redis, so a nonce used
at the API cannot be replayed at a worker and vice versa. The store fails closed:
if Redis is unreachable it raises, and a request is never accepted unchecked.

These tests use an in-process fake that mimics `redis.Redis.set(nx=, ex=)` and a
broken client that raises `redis.RedisError`, so no real Redis is required.
"""

from __future__ import annotations

import pytest
import redis

from src.infrastructure.redis_nonce_store import (
    NonceStoreUnavailableError,
    RedisNonceStore,
)


class _FakeRedis:
    """One shared backing dict models 'one Redis' seen by several store objects."""

    def __init__(self) -> None:
        self.store: dict[str, tuple[str, int | None]] = {}

    def set(self, key, value, ex=None, nx=False):
        if nx and key in self.store:
            return None
        self.store[key] = (value, ex)
        return True


class _BrokenRedis:
    def set(self, *args, **kwargs):
        raise redis.RedisError("connection refused")


@pytest.mark.unit
@pytest.mark.security
def test_ttl_and_prefix():
    """The key carries the configured prefix and a sub-second TTL is refused."""
    client = _FakeRedis()
    store = RedisNonceStore(client, key_prefix="np")

    assert store.check_and_record("n1", now=1000, ttl_seconds=30) is True
    assert "np:n1" in client.store

    with pytest.raises(ValueError):
        store.check_and_record("n2", now=1000, ttl_seconds=0)


@pytest.mark.unit
@pytest.mark.security
def test_empty_prefix_is_refused():
    with pytest.raises(ValueError):
        RedisNonceStore(_FakeRedis(), key_prefix="")


@pytest.mark.unit
@pytest.mark.security
def test_replay_rejected_across_instances():
    """Two stores over one Redis: the first records, the second sees the replay."""
    client = _FakeRedis()
    api_store = RedisNonceStore(client, key_prefix="nonce")
    worker_store = RedisNonceStore(client, key_prefix="nonce")

    assert api_store.check_and_record("shared", now=1000, ttl_seconds=30) is True
    assert worker_store.check_and_record("shared", now=1000, ttl_seconds=30) is False


@pytest.mark.unit
@pytest.mark.security
def test_distinct_nonces_are_each_recorded():
    store = RedisNonceStore(_FakeRedis())
    assert store.check_and_record("a", now=1000, ttl_seconds=30) is True
    assert store.check_and_record("b", now=1000, ttl_seconds=30) is True
    assert store.check_and_record("a", now=1000, ttl_seconds=30) is False


@pytest.mark.unit
@pytest.mark.security
def test_outage_fails_closed():
    """A Redis error becomes NonceStoreUnavailableError, so the request is rejected."""
    store = RedisNonceStore(_BrokenRedis())
    with pytest.raises(NonceStoreUnavailableError):
        store.check_and_record("n", now=1000, ttl_seconds=30)
