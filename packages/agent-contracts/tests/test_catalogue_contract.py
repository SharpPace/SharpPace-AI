"""Task 8.03 - agent descriptor and catalogue schemas, shared paths and supported versions.

RED phase: these names are not in ``agent_contracts.v1`` yet.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from agent_contracts.v1 import (
    AGENT_DESCRIPTOR_PATH,
    AGENT_INVOKE_PATH,
    SUPPORTED_CONTRACT_VERSIONS,
    AgentDescriptor,
    CatalogueEntry,
    CatalogueResponse,
)


def descriptor(**over) -> dict:
    data = {
        "contract_version": "1.0",
        "agent_id": "customer-support-agent",
        "supported_contract_versions": ["1.0"],
        "declared_capabilities": ["knowledge.view", "tools.get_order_status"],
    }
    data.update(over)
    return data


def entry(**over) -> dict:
    data = {
        "agent_id": "customer-support-agent",
        "enabled": True,
        "state": "healthy",
        "contract_version": "1.0",
        "declared_capabilities": ["knowledge.view", "tools.get_order_status"],
        "effective_capabilities": ["knowledge.view"],
        "last_checked_epoch_ms": 1_760_000_000_000,
        "last_error_code": None,
    }
    data.update(over)
    return data


@pytest.mark.unit
def test_shared_paths_and_versions():
    assert AGENT_INVOKE_PATH == "/api/v1/agent/invoke"
    assert AGENT_DESCRIPTOR_PATH == "/api/v1/agent/descriptor"
    assert frozenset({"1.0"}) == SUPPORTED_CONTRACT_VERSIONS


@pytest.mark.unit
def test_descriptor_round_trips():
    model = AgentDescriptor.model_validate(descriptor())
    assert AgentDescriptor.model_validate_json(model.model_dump_json()) == model


@pytest.mark.unit
def test_descriptor_forbids_extra_fields_so_no_secrets_ride_along():
    for field in ("api_key", "base_url", "system_prompt"):
        with pytest.raises(ValidationError):
            AgentDescriptor.model_validate(descriptor(**{field: "x"}))


@pytest.mark.unit
@pytest.mark.parametrize(
    "versions", [[], ["v1"], ["1"], ["1.0.0"], ["1.0"] * 6, ["a.b"]]
)
def test_supported_versions_are_bounded_and_well_formed(versions):
    with pytest.raises(ValidationError):
        AgentDescriptor.model_validate(descriptor(supported_contract_versions=versions))


@pytest.mark.unit
def test_descriptor_must_support_the_version_it_speaks():
    with pytest.raises(ValidationError):
        AgentDescriptor.model_validate(descriptor(supported_contract_versions=["2.0"]))


@pytest.mark.unit
def test_descriptor_can_advertise_newer_versions_alongside_v1():
    model = AgentDescriptor.model_validate(
        descriptor(supported_contract_versions=["1.0", "2.0"])
    )
    assert model.supported_contract_versions == ["1.0", "2.0"]


@pytest.mark.unit
@pytest.mark.parametrize("bad", ["Tools.Read", "tools.", "x", "tools read"])
def test_descriptor_capabilities_use_the_capability_format(bad):
    with pytest.raises(ValidationError):
        AgentDescriptor.model_validate(descriptor(declared_capabilities=[bad]))


@pytest.mark.unit
def test_descriptor_capability_list_is_bounded():
    caps = [f"tools.cap_{i}" for i in range(65)]
    with pytest.raises(ValidationError):
        AgentDescriptor.model_validate(descriptor(declared_capabilities=caps))


@pytest.mark.unit
def test_catalogue_entry_round_trips():
    model = CatalogueEntry.model_validate(entry())
    assert CatalogueEntry.model_validate_json(model.model_dump_json()) == model


@pytest.mark.unit
@pytest.mark.parametrize("state", ["healthy", "degraded", "unhealthy", "unknown"])
def test_enabled_entry_states(state):
    assert CatalogueEntry.model_validate(entry(state=state)).state == state


@pytest.mark.unit
def test_unknown_state_is_rejected():
    with pytest.raises(ValidationError):
        CatalogueEntry.model_validate(entry(state="great"))


@pytest.mark.unit
def test_disabled_and_state_must_agree():
    assert (
        CatalogueEntry.model_validate(entry(enabled=False, state="disabled")).enabled
        is False
    )
    with pytest.raises(ValidationError):
        CatalogueEntry.model_validate(entry(enabled=False, state="healthy"))
    with pytest.raises(ValidationError):
        CatalogueEntry.model_validate(entry(enabled=True, state="disabled"))


@pytest.mark.unit
def test_effective_capabilities_can_never_exceed_declared():
    with pytest.raises(ValidationError):
        CatalogueEntry.model_validate(
            entry(effective_capabilities=["tools.issue_refund"])
        )


@pytest.mark.unit
def test_catalogue_entry_never_exposes_endpoints_or_secrets():
    for field in ("base_url", "url", "signing_key", "secret"):
        with pytest.raises(ValidationError):
            CatalogueEntry.model_validate(entry(**{field: "x"}))


@pytest.mark.unit
@pytest.mark.parametrize("code", ["Has Space", "UPPER", "x" * 65, ""])
def test_last_error_code_is_a_safe_token(code):
    with pytest.raises(ValidationError):
        CatalogueEntry.model_validate(entry(last_error_code=code))


@pytest.mark.unit
def test_catalogue_response_round_trips_and_is_bounded():
    response = CatalogueResponse.model_validate(
        {"contract_version": "1.0", "agents": [entry()]}
    )
    assert CatalogueResponse.model_validate_json(response.model_dump_json()) == response
    many = [entry(agent_id=f"agent-{i:02d}") for i in range(21)]
    with pytest.raises(ValidationError):
        CatalogueResponse.model_validate({"contract_version": "1.0", "agents": many})


@pytest.mark.unit
def test_catalogue_agent_ids_are_unique():
    with pytest.raises(ValidationError):
        CatalogueResponse.model_validate(
            {"contract_version": "1.0", "agents": [entry(), entry()]}
        )


@pytest.mark.unit
def test_catalogue_response_version_is_pinned():
    with pytest.raises(ValidationError):
        CatalogueResponse.model_validate({"contract_version": "2.0", "agents": []})
