"""Task 8.03 - descriptor probing and capability-drift handling.

RED phase: ``src.modules.agent_registry.prober`` does not exist yet.
"""

from __future__ import annotations

import json

import httpx
import pytest
from agent_contracts.signing import (
    KEY_ID_HEADER,
    NONCE_HEADER,
    SIGNATURE_HEADER,
    TIMESTAMP_HEADER,
    verify_request,
)

from src.main import create_app
from src.modules.agent_registry.health import AgentHealthTracker
from src.modules.agent_registry.prober import AgentProber
from src.modules.agent_registry.registry import (
    SUPPORT_AGENT_CAPABILITIES,
    AgentEntry,
    AgentRegistry,
)
from tests.conftest import (
    HOP2_KEY,
    SUPPORT,
    AgentStub,
    context_data,
    make_settings,
    orchestrate_payload,
    post_orchestrate,
)

DESCRIPTOR_PATH = "/api/v1/agent/descriptor"
URL = "http://customer-support-agent:8000"


def descriptor(**over) -> dict:
    data = {
        "contract_version": "1.0",
        "agent_id": SUPPORT,
        "supported_contract_versions": ["1.0"],
        "declared_capabilities": sorted(SUPPORT_AGENT_CAPABILITIES),
    }
    data.update(over)
    return data


class Recorder:
    def __init__(self, payload=None, status=200, raw: bytes | None = None, exc=None):
        self.payload, self.status, self.raw, self.exc = payload, status, raw, exc
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.exc is not None:
            raise self.exc
        if self.raw is not None:
            return httpx.Response(self.status, content=self.raw)
        return httpx.Response(
            self.status, json=self.payload if self.payload is not None else descriptor()
        )


def make(recorder: Recorder, *, entries=None, clock=lambda: 1000.0, **kw):
    health = AgentHealthTracker(failure_threshold=3, cooldown_seconds=30, clock=clock)
    entries = entries or [AgentEntry(SUPPORT, URL, True, SUPPORT_AGENT_CAPABILITIES)]
    registry = AgentRegistry(entries, health=health)
    prober = AgentProber(
        client=httpx.AsyncClient(transport=httpx.MockTransport(recorder)),
        signing_keys={"k1": HOP2_KEY},
        signing_key_id="k1",
        max_response_bytes=65_536,
        registry=registry,
        clock_ms=lambda: 5_000,
        clock_seconds=lambda: 1_700_000_000,
    )
    return prober, registry


@pytest.mark.unit
async def test_healthy_probe_marks_the_agent_healthy_with_full_capabilities():
    prober, registry = make(Recorder())
    await prober.probe(SUPPORT)
    state = registry.describe(now_ms=6_000)[0]
    assert state.state == "healthy"
    assert state.last_checked_epoch_ms == 5_000
    assert set(state.effective_capabilities) == set(SUPPORT_AGENT_CAPABILITIES)
    assert state.last_error_code is None


@pytest.mark.unit
async def test_probe_is_a_signed_get_with_an_empty_body_to_the_descriptor_path():
    rec = Recorder()
    prober, _ = make(rec)
    await prober.probe(SUPPORT)
    request = rec.requests[0]
    assert request.method == "GET"
    assert request.url.path == DESCRIPTOR_PATH
    assert request.content == b""
    verify_request(
        keys={"k1": HOP2_KEY},
        key_id=request.headers[KEY_ID_HEADER],
        method="GET",
        path=DESCRIPTOR_PATH,
        timestamp=int(request.headers[TIMESTAMP_HEADER]),
        nonce=request.headers[NONCE_HEADER],
        body=b"",
        signature=request.headers[SIGNATURE_HEADER],
        now=1_700_000_000,
    )


@pytest.mark.unit
async def test_probe_uses_a_fresh_nonce_every_time():
    rec = Recorder()
    prober, _ = make(rec)
    await prober.probe(SUPPORT)
    await prober.probe(SUPPORT)
    assert (
        rec.requests[0].headers[NONCE_HEADER] != rec.requests[1].headers[NONCE_HEADER]
    )


@pytest.mark.unit
async def test_agent_id_mismatch_is_unhealthy_and_makes_the_agent_unavailable():
    prober, registry = make(Recorder(descriptor(agent_id="sales-agent")))
    await prober.probe(SUPPORT)
    state = registry.describe(now_ms=6_000)[0]
    assert state.state == "unhealthy"
    assert state.last_error_code == "descriptor_mismatch"
    assert registry.available(SUPPORT) is None


@pytest.mark.unit
async def test_unsupported_contract_version_is_unhealthy():
    prober, registry = make(
        Recorder(
            descriptor(contract_version="2.0", supported_contract_versions=["2.0"])
        )
    )
    await prober.probe(SUPPORT)
    state = registry.describe(now_ms=6_000)[0]
    assert (state.state, state.last_error_code) == ("unhealthy", "unsupported_contract")
    assert registry.available(SUPPORT) is None


@pytest.mark.unit
@pytest.mark.parametrize(
    "recorder",
    [
        Recorder(raw=b"not json"),
        Recorder(raw=b"[]"),
        Recorder(payload={"agent_id": SUPPORT}),
        Recorder(payload=descriptor(extra_field="x")),
        Recorder(payload=descriptor(declared_capabilities=["BAD CAP"])),
        Recorder(raw=b"{" + b" " * 70_000 + b"}"),
    ],
)
async def test_invalid_or_oversized_descriptors_are_unhealthy(recorder):
    prober, registry = make(recorder)
    await prober.probe(SUPPORT)
    state = registry.describe(now_ms=6_000)[0]
    assert (state.state, state.last_error_code) == ("unhealthy", "descriptor_invalid")


@pytest.mark.unit
async def test_fewer_advertised_capabilities_degrade_and_narrow_the_effective_set():
    advertised = ["knowledge.view", "tools.get_product_information"]
    prober, registry = make(Recorder(descriptor(declared_capabilities=advertised)))
    await prober.probe(SUPPORT)
    state = registry.describe(now_ms=6_000)[0]
    assert state.state == "degraded"
    assert state.last_error_code == "capability_drift"
    assert set(state.effective_capabilities) == set(advertised)
    assert set(state.declared_capabilities) == set(SUPPORT_AGENT_CAPABILITIES)
    assert registry.available(SUPPORT) is not None  # degraded still serves


@pytest.mark.unit
async def test_extra_advertised_capabilities_never_widen_the_effective_set():
    wider = sorted(SUPPORT_AGENT_CAPABILITIES) + [
        "billing.refund",
        "tools.issue_refund",
    ]
    prober, registry = make(Recorder(descriptor(declared_capabilities=wider)))
    await prober.probe(SUPPORT)
    state = registry.describe(now_ms=6_000)[0]
    assert state.state == "healthy"
    assert set(state.effective_capabilities) == set(SUPPORT_AGENT_CAPABILITIES)
    assert "billing.refund" not in state.effective_capabilities
    assert registry.effective_capabilities(SUPPORT) == SUPPORT_AGENT_CAPABILITIES


@pytest.mark.unit
async def test_transport_failures_record_a_breaker_failure_and_keep_the_agent_unknown_or_unhealthy():
    prober, registry = make(Recorder(exc=httpx.ConnectError("refused")))
    for _ in range(3):
        await prober.probe(SUPPORT)
    assert registry.available(SUPPORT) is None
    assert registry.describe(now_ms=6_000)[0].last_error_code == "agent_unavailable"


@pytest.mark.unit
@pytest.mark.parametrize("status", [401, 403, 404, 500, 503])
async def test_non_200_responses_are_agent_errors(status):
    prober, registry = make(Recorder(status=status, payload={"detail": "x"}))
    await prober.probe(SUPPORT)
    state = registry.describe(now_ms=6_000)[0]
    assert state.state in {"unhealthy", "unknown"}
    assert state.last_error_code == "agent_error"


@pytest.mark.unit
async def test_redirects_are_not_followed_by_the_prober():
    rec = Recorder(status=302, raw=b"")
    prober, registry = make(rec)
    await prober.probe(SUPPORT)
    assert len(rec.requests) == 1
    assert registry.describe(now_ms=6_000)[0].last_error_code == "agent_error"


@pytest.mark.unit
async def test_a_good_probe_after_failures_resets_the_breaker():
    rec = Recorder(exc=httpx.ConnectError("refused"))
    prober, registry = make(rec)
    for _ in range(3):
        await prober.probe(SUPPORT)
    assert registry.available(SUPPORT) is None
    rec.exc = None
    await prober.probe(SUPPORT)
    assert registry.available(SUPPORT) is not None
    assert registry.describe(now_ms=6_000)[0].state == "healthy"


@pytest.mark.unit
async def test_probe_all_skips_disabled_agents_and_survives_one_failure():
    entries = [
        AgentEntry(SUPPORT, URL, True, SUPPORT_AGENT_CAPABILITIES),
        AgentEntry(
            "sales-agent",
            "http://sales-agent:8000",
            True,
            frozenset({"knowledge.view"}),
        ),
        AgentEntry(
            "legacy-agent",
            "http://legacy-agent:8000",
            False,
            frozenset({"knowledge.view"}),
        ),
    ]

    def route(request: httpx.Request) -> httpx.Response:
        if request.url.host == "sales-agent":
            raise httpx.ConnectError("down")
        return httpx.Response(200, json=descriptor())

    prober, registry = make(route, entries=entries)  # type: ignore[arg-type]
    await prober.probe_all()
    states = {s.agent_id: s for s in registry.describe(now_ms=6_000)}
    assert states[SUPPORT].state == "healthy"
    assert states["sales-agent"].last_error_code == "agent_unavailable"
    assert states["legacy-agent"].state == "disabled"
    assert states["legacy-agent"].last_checked_epoch_ms is None


@pytest.mark.unit
async def test_probe_of_an_unknown_agent_id_is_a_no_op():
    rec = Recorder()
    prober, _ = make(rec)
    await prober.probe("ghost-agent")
    assert rec.requests == []


@pytest.mark.unit
async def test_probe_never_logs_or_exposes_the_signing_secret(caplog):
    prober, registry = make(Recorder(descriptor(agent_id="sales-agent")))
    with caplog.at_level("DEBUG"):
        await prober.probe(SUPPORT)
    assert HOP2_KEY not in caplog.text
    assert HOP2_KEY not in json.dumps(
        [s.model_dump() for s in registry.describe(now_ms=1)]
    )


def build_app(agent_handler, descriptor_handler):
    def transport(request: httpx.Request) -> httpx.Response:
        if request.url.path == DESCRIPTOR_PATH:
            return descriptor_handler(request)
        return agent_handler(request)

    app = create_app(make_settings(), agent_transport=httpx.MockTransport(transport))
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://planner"
    )


@pytest.mark.unit
async def test_delegation_sends_only_the_effective_capabilities_after_drift():
    """Drift narrows what the agent receives; it can never widen it."""
    stub = AgentStub()
    advertised = ["knowledge.view"]
    client = build_app(
        stub,
        lambda r: httpx.Response(
            200, json=descriptor(declared_capabilities=advertised)
        ),
    )
    from tests.conftest import hop_headers

    body = b""
    probe = await client.post(
        "/api/v1/agents/probe",
        content=body,
        headers=hop_headers(body, path="/api/v1/agents/probe"),
    )
    assert probe.status_code == 200
    payload = orchestrate_payload(context=context_data())
    result = await post_orchestrate(client, payload)
    assert result.status_code == 200
    sent = stub.bodies[0]["context"]["allowed_capabilities"]
    assert sent == ["knowledge.view"]
