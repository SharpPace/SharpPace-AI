"""Task 8.04 - edge and fail-closed cases for the hop-2 routes."""

from __future__ import annotations

import json
import uuid

import pytest
from agent_contracts.replay import NonceStoreUnavailableError
from agent_contracts.signing import TIMESTAMP_HEADER

from src.modules.agent_runtime.adapter import _safe_code
from src.modules.knowledge.retrieval import Evidence
from tests.conftest import FakeProvider
from tests.hop2 import (
    INVOKE_PATH,
    agent_request,
    build_app,
    client_for,
    hop2_headers,
    make_settings,
)


class DownStore:
    def check_and_record(self, nonce, *, now, ttl_seconds):
        raise NonceStoreUnavailableError("down")


@pytest.mark.unit
@pytest.mark.security
async def test_an_unreachable_nonce_store_fails_closed_with_503_and_runs_nothing():
    provider = FakeProvider()
    app = build_app(make_settings(), provider)
    app.state.nonce_store = DownStore()
    body = json.dumps(agent_request()).encode()
    response = await client_for(app).post(
        INVOKE_PATH, content=body, headers=hop2_headers(body)
    )
    assert response.status_code == 503
    assert response.json()["code"] == "service_unavailable"
    assert provider.calls == []


@pytest.mark.unit
@pytest.mark.security
@pytest.mark.parametrize("value", ["abc", "", "1.5", "NaN"])
async def test_a_malformed_timestamp_header_is_a_uniform_401(value):
    provider = FakeProvider()
    client = client_for(build_app(make_settings(), provider))
    body = json.dumps(agent_request()).encode()
    headers = hop2_headers(body) | {TIMESTAMP_HEADER: value}
    response = await client.post(INVOKE_PATH, content=body, headers=headers)
    assert response.status_code == 401
    assert response.json()["detail"] == "Authentication failed."
    assert provider.calls == []


@pytest.mark.unit
@pytest.mark.security
async def test_a_huge_declared_content_length_is_refused_before_reading_the_body():
    client = client_for(
        build_app(make_settings(max_request_body_bytes=1024), FakeProvider())
    )
    body = json.dumps(agent_request()).encode()
    headers = hop2_headers(body) | {"content-length": "999999"}
    response = await client.post(INVOKE_PATH, content=body, headers=headers)
    assert response.status_code in {400, 413}


@pytest.mark.unit
async def test_an_unparseable_fetch_time_becomes_no_fetch_time_not_an_error():
    class Retriever:
        async def retrieve(self, **_):
            return [
                Evidence(
                    label="S1",
                    chunk_id=1,
                    source_id="s",
                    content="Ships in two days.",
                    distance=0.1,
                    location="loc",
                    title="Policy",
                    fetched_at="not-a-date",
                )
            ]

    app = build_app(make_settings(), FakeProvider(reply="Two days [S1]."), Retriever())
    payload = agent_request()
    payload["context"].update(
        knowledge_base_ids=[str(uuid.uuid4())], embedding_model_key="m@1024"
    )
    body = json.dumps(payload).encode()
    response = await client_for(app).post(
        INVOKE_PATH, content=body, headers=hop2_headers(body)
    )
    assert response.json()["citations"][0]["fetched_at"] is None


@pytest.mark.unit
@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("uncertain", "uncertain"),
        ("Needs Review!", "needs_review"),
        ("  ", "fallback"),
        (None, "fallback"),
        ("9lives", "fallback"),
        ("x" * 200, "x" * 64),
    ],
)
def test_error_and_reason_codes_are_always_safe_tokens(raw, expected):
    assert _safe_code(raw, "fallback") == expected
