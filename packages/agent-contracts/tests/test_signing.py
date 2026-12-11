"""Task 8.01 - shared HMAC signing helper (agent_contracts.signing).

Byte-compatible with the existing Phase 6/7 scheme in ai/ and backend/ (canonical string
``METHOD.path.timestamp.nonce.sha256(body)``, headers ``X-SharpPace-*``). ``X-Key-Id`` is a
selector header that supports rotation; it is not part of the signed string.

Vectors in ``vectors/hmac_v1.json`` were generated from the existing implementation, so a pass
here proves the shared helper matches what Django and the AI service already do.

RED phase: ``agent_contracts.signing`` does not exist yet.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from agent_contracts.signing import (
    KEY_ID_HEADER,
    NONCE_HEADER,
    SIGNATURE_HEADER,
    TIMESTAMP_HEADER,
    ExpiredRequestError,
    InvalidKeyError,
    InvalidSignatureError,
    UnknownKeyError,
    sign_request,
    verify_request,
)

VECTORS = json.loads(
    (Path(__file__).parent / "vectors" / "hmac_v1.json").read_text("utf-8")
)
SECRET_A = "contract-test-secret-0123456789abcdef-v1"
SECRET_B = "another-active-key-0123456789abcdef-v2"
NOW = 1_760_000_100


def _signed(**over):
    values = dict(
        secret=SECRET_A,
        method="POST",
        path="/api/v1/orchestrate",
        timestamp=NOW,
        nonce="nonce-x",
        body=b'{"message":"hi"}',
    )
    values.update(over)
    signature = sign_request(**values)
    return values, signature


def _verify(values, signature, *, keys=None, key_id="k1", now=NOW, **over):
    kwargs = dict(
        keys={"k1": SECRET_A} if keys is None else keys,
        key_id=key_id,
        method=values["method"],
        path=values["path"],
        timestamp=values["timestamp"],
        nonce=values["nonce"],
        body=values["body"],
        signature=signature,
        now=now,
    )
    kwargs.update(over)
    return verify_request(**kwargs)


@pytest.mark.unit
def test_header_names_match_the_existing_scheme():
    assert TIMESTAMP_HEADER == "X-SharpPace-Timestamp"
    assert NONCE_HEADER == "X-SharpPace-Nonce"
    assert SIGNATURE_HEADER == "X-SharpPace-Signature"
    assert KEY_ID_HEADER == "X-Key-Id"


@pytest.mark.unit
@pytest.mark.parametrize("vector", VECTORS, ids=[v["name"] for v in VECTORS])
def test_shared_vectors(vector):
    signature = sign_request(
        secret=vector["secret"],
        method=vector["method"],
        path=vector["path"],
        timestamp=vector["timestamp"],
        nonce=vector["nonce"],
        body=vector["body"].encode("utf-8"),
    )
    assert signature == vector["signature"]


@pytest.mark.unit
@pytest.mark.parametrize("vector", VECTORS, ids=[v["name"] for v in VECTORS])
def test_shared_vectors_verify(vector):
    verify_request(
        keys={"k1": vector["secret"]},
        key_id="k1",
        method=vector["method"],
        path=vector["path"],
        timestamp=vector["timestamp"],
        nonce=vector["nonce"],
        body=vector["body"].encode("utf-8"),
        signature=vector["signature"],
        now=vector["timestamp"],
    )


@pytest.mark.unit
def test_valid_signature_verifies():
    values, signature = _signed()
    _verify(values, signature)


@pytest.mark.unit
def test_signature_is_case_and_whitespace_tolerant():
    values, signature = _signed()
    _verify(values, f"  {signature.upper()} \n")


@pytest.mark.unit
@pytest.mark.parametrize(
    "tamper",
    [
        {"body": b'{"message":"hello"}'},
        {"path": "/api/v1/other"},
        {"method": "GET"},
        {"nonce": "nonce-y"},
        {"timestamp": NOW - 1},
    ],
)
def test_any_tampered_part_is_rejected(tamper):
    values, signature = _signed()
    with pytest.raises(InvalidSignatureError):
        _verify({**values, **tamper}, signature)


@pytest.mark.unit
def test_wrong_secret_is_rejected():
    values, signature = _signed(secret=SECRET_B)
    with pytest.raises(InvalidSignatureError):
        _verify(values, signature)


@pytest.mark.unit
@pytest.mark.parametrize("signature", ["", "zz", "é" * 64, "0" * 64, "a" * 63])
def test_malformed_signature_is_invalid_not_a_crash(signature):
    values, _ = _signed()
    with pytest.raises(InvalidSignatureError):
        _verify(values, signature)


@pytest.mark.unit
def test_stale_request_is_rejected():
    values, signature = _signed()
    with pytest.raises(ExpiredRequestError):
        _verify(values, signature, now=NOW + 31, max_age_seconds=30)


@pytest.mark.unit
def test_request_at_the_age_limit_is_accepted():
    values, signature = _signed()
    _verify(values, signature, now=NOW + 30, max_age_seconds=30)


@pytest.mark.unit
def test_future_dated_request_is_rejected():
    values, signature = _signed(timestamp=NOW + 6)
    with pytest.raises(ExpiredRequestError):
        _verify(values, signature, now=NOW, max_future_skew_seconds=5)


@pytest.mark.unit
def test_freshness_is_checked_before_the_signature():
    """A stale request with a bad signature reports staleness, so nothing leaks via timing of the MAC."""
    values, _ = _signed()
    with pytest.raises(ExpiredRequestError):
        _verify(values, "0" * 64, now=NOW + 1000)


@pytest.mark.unit
def test_unknown_key_id_is_rejected():
    values, signature = _signed()
    with pytest.raises(UnknownKeyError):
        _verify(values, signature, key_id="nope")


@pytest.mark.unit
def test_two_active_keys_support_zero_downtime_rotation():
    keys = {"old": SECRET_A, "new": SECRET_B}
    old_values, old_signature = _signed(secret=SECRET_A)
    new_values, new_signature = _signed(secret=SECRET_B)
    _verify(old_values, old_signature, keys=keys, key_id="old")
    _verify(new_values, new_signature, keys=keys, key_id="new")
    with pytest.raises(InvalidSignatureError):
        _verify(new_values, new_signature, keys=keys, key_id="old")


@pytest.mark.unit
def test_more_than_two_active_keys_are_refused():
    values, signature = _signed()
    keys = {"a": SECRET_A, "b": SECRET_B, "c": "third-key-0123456789abcdef-0123456789"}
    with pytest.raises(InvalidKeyError):
        _verify(values, signature, keys=keys, key_id="a")


@pytest.mark.unit
def test_short_keys_are_refused_for_signing_and_verifying():
    short = "x" * 31
    with pytest.raises(InvalidKeyError):
        sign_request(
            secret=short, method="POST", path="/p", timestamp=NOW, nonce="n", body=b""
        )
    values, signature = _signed()
    with pytest.raises(InvalidKeyError):
        _verify(values, signature, keys={"k1": short})


@pytest.mark.unit
def test_empty_key_set_is_refused():
    values, signature = _signed()
    with pytest.raises(InvalidKeyError):
        _verify(values, signature, keys={})
