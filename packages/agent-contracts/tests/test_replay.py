"""Task 8.02 - shared replay protection (agent_contracts.replay).

Nonce stores are part of the HMAC scheme (a signature without replay protection is
replayable), so they live beside the signer. The Redis store takes any client with
``set(name, value, ex=, nx=)``; this package does not import redis.

RED phase: ``agent_contracts.replay`` does not exist yet.
"""

from __future__ import annotations

import pytest

from agent_contracts.replay import (
    InMemoryNonceStore,
    NonceStore,
    NonceStoreUnavailableError,
    RedisNonceStore,
)


class FakeRedis:
    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.keys: set[str] = set()
        self.fail = False

    def set(self, name, value, ex=None, nx=False):
        self.calls.append((name, value, ex, nx))
        if self.fail:
            raise ConnectionError("redis down")
        if nx and name in self.keys:
            return None
        self.keys.add(name)
        return True


@pytest.mark.unit
def test_both_stores_satisfy_the_protocol():
    assert isinstance(InMemoryNonceStore(), NonceStore)
    assert isinstance(RedisNonceStore(FakeRedis()), NonceStore)


@pytest.mark.unit
def test_in_memory_first_use_is_fresh_second_is_replay():
    store = InMemoryNonceStore()
    assert store.check_and_record("n1", now=100, ttl_seconds=35) is True
    assert store.check_and_record("n1", now=101, ttl_seconds=35) is False


@pytest.mark.unit
def test_in_memory_nonce_can_be_reused_after_the_window():
    store = InMemoryNonceStore()
    assert store.check_and_record("n1", now=100, ttl_seconds=35)
    assert store.check_and_record("n1", now=136, ttl_seconds=35)


@pytest.mark.unit
def test_in_memory_store_fails_closed_when_full():
    """A full store refuses new nonces instead of evicting a live one."""
    store = InMemoryNonceStore(max_entries=2)
    assert store.check_and_record("a", now=100, ttl_seconds=35)
    assert store.check_and_record("b", now=100, ttl_seconds=35)
    assert store.check_and_record("c", now=101, ttl_seconds=35) is False
    assert store.check_and_record("a", now=101, ttl_seconds=35) is False
    assert store.check_and_record("c", now=200, ttl_seconds=35) is True


@pytest.mark.unit
def test_redis_store_uses_atomic_set_nx_ex_with_a_prefix():
    client = FakeRedis()
    store = RedisNonceStore(client, key_prefix="planner")
    assert store.check_and_record("k1:abc", now=0, ttl_seconds=35) is True
    assert client.calls == [("planner:k1:abc", "1", 35, True)]
    assert store.check_and_record("k1:abc", now=0, ttl_seconds=35) is False


@pytest.mark.unit
def test_redis_store_fails_closed_when_unreachable():
    client = FakeRedis()
    client.fail = True
    with pytest.raises(NonceStoreUnavailableError):
        RedisNonceStore(client).check_and_record("n", now=0, ttl_seconds=35)


@pytest.mark.unit
def test_redis_store_rejects_bad_arguments():
    with pytest.raises(ValueError):
        RedisNonceStore(FakeRedis(), key_prefix="")
    with pytest.raises(ValueError):
        RedisNonceStore(FakeRedis()).check_and_record("n", now=0, ttl_seconds=0)
