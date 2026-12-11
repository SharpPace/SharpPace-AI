"""Task 8.04 - one signer, one replay store: the agent reuses ``agent_contracts``.

Two copies of signing or replay logic is a defect (CLAUDE.md 5a). The existing
Django-hop module keeps its public names but delegates to the shared package.

RED phase: the service still carries its own nonce stores.
"""

from __future__ import annotations

import pytest
from agent_contracts import replay

from src.infrastructure import internal_auth, redis_nonce_store


@pytest.mark.unit
def test_in_memory_nonce_store_is_the_shared_one():
    assert internal_auth.InMemoryNonceStore is replay.InMemoryNonceStore


@pytest.mark.unit
def test_redis_nonce_store_extends_the_shared_one_and_keeps_from_url():
    assert issubclass(redis_nonce_store.RedisNonceStore, replay.RedisNonceStore)
    assert callable(redis_nonce_store.RedisNonceStore.from_url)


@pytest.mark.unit
def test_nonce_store_unavailable_error_is_the_shared_exception():
    assert (
        redis_nonce_store.NonceStoreUnavailableError
        is replay.NonceStoreUnavailableError
    )


@pytest.mark.unit
def test_django_hop_signature_scheme_is_unchanged():
    """The Django hop keeps its scheme; only the replay stores are shared."""
    import hashlib
    import hmac
    import time

    token = "unit-token-0123456789abcdef0123"  # noqa: S105
    now = int(time.time())
    body = b'{"a":1}'
    canonical = f"POST./p.{now}.n1.{hashlib.sha256(body).hexdigest()}".encode()
    signature = hmac.new(token.encode(), canonical, hashlib.sha256).hexdigest()
    internal_auth.verify_internal_signature(
        token=token,
        method="POST",
        path="/p",
        timestamp=now,
        nonce="n1",
        body=body,
        signature=signature,
        max_age_seconds=30,
        now=now,
    )
    with pytest.raises(internal_auth.InvalidSignatureError):
        internal_auth.verify_internal_signature(
            token=token,
            method="POST",
            path="/p",
            timestamp=now,
            nonce="n1",
            body=b'{"a":2}',
            signature=signature,
            max_age_seconds=30,
            now=now,
        )


@pytest.mark.unit
def test_requirements_pin_the_local_contracts_package():
    from pathlib import Path

    text = (
        Path(__file__).resolve().parents[2] / "requirements" / "base.txt"
    ).read_text()
    assert "../../packages/agent-contracts" in text
