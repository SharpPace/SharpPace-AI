"""Task 8.03 - the validated deployment catalogue.

RED phase: ``InvalidAgentEntryError``, ``AgentRegistry`` validation, ``describe`` and the
``additional_agents`` / ``planner_environment`` settings do not exist yet.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from src.modules.agent_registry.registry import (
    AgentEntry,
    AgentRegistry,
    InvalidAgentEntryError,
)
from tests.conftest import SUPPORT, make_settings

CAPS = frozenset({"knowledge.view"})


def entry(**over) -> AgentEntry:
    values = dict(
        agent_id="sales-agent",
        base_url="http://sales-agent:8000",
        enabled=True,
        declared_capabilities=CAPS,
    )
    values.update(over)
    return AgentEntry(**values)


@pytest.mark.unit
def test_valid_entry_is_accepted():
    registry = AgentRegistry([entry()])
    assert registry.get("sales-agent") is not None


@pytest.mark.unit
@pytest.mark.parametrize(
    "url",
    [
        "ftp://sales-agent:8000",
        "sales-agent:8000",
        "http://",
        "http://user:pw@sales-agent:8000",
        "http://sales-agent:8000/path",
        "http://sales-agent:8000?x=1",
        "http://sales-agent:8000/#frag",
        "http://169.254.169.254",
        "http://169.254.169.254:80",
        "http://[fd00:ec2::254]",
        "http://0.0.0.0:8000",
        "http://224.0.0.1:8000",
        "http://127.0.0.1:8000" + "\n",
    ],
)
def test_unsafe_or_malformed_agent_urls_are_refused(url):
    with pytest.raises(InvalidAgentEntryError):
        AgentRegistry([entry(base_url=url)])


@pytest.mark.unit
def test_trailing_slash_is_accepted_and_loopback_is_dev_only():
    AgentRegistry([entry(base_url="http://sales-agent:8000/")])
    AgentRegistry([entry(base_url="http://127.0.0.1:8000")])
    with pytest.raises(InvalidAgentEntryError):
        AgentRegistry([entry(base_url="https://127.0.0.1:8000")], environment="prod")


@pytest.mark.unit
def test_production_requires_https():
    AgentRegistry([entry(base_url="https://sales-agent:8443")], environment="prod")
    with pytest.raises(InvalidAgentEntryError):
        AgentRegistry([entry()], environment="prod")


@pytest.mark.unit
@pytest.mark.parametrize("version", ["2.0", "1", "v1", "", "1.0.0"])
def test_unsupported_contract_versions_are_refused(version):
    with pytest.raises(InvalidAgentEntryError):
        AgentRegistry([entry(contract_version=version)])


@pytest.mark.unit
@pytest.mark.parametrize("agent_id", ["Sales", "ab", "sales_agent", "platform-planner"])
def test_agent_ids_are_validated_and_the_planner_id_is_reserved(agent_id):
    with pytest.raises(InvalidAgentEntryError):
        AgentRegistry([entry(agent_id=agent_id)])


@pytest.mark.unit
@pytest.mark.parametrize(
    "caps", [{"Tools.Read"}, {"tools."}, {"x"}, {f"tools.c_{i}" for i in range(65)}]
)
def test_declared_capabilities_must_be_well_formed_and_bounded(caps):
    with pytest.raises(InvalidAgentEntryError):
        AgentRegistry([entry(declared_capabilities=frozenset(caps))])


@pytest.mark.unit
def test_duplicate_ids_and_too_many_agents_are_refused():
    with pytest.raises(InvalidAgentEntryError):
        AgentRegistry([entry(), entry()])
    many = [entry(agent_id=f"agent-{i:02d}") for i in range(11)]
    with pytest.raises(InvalidAgentEntryError):
        AgentRegistry(many)


@pytest.mark.unit
def test_invalid_entry_error_is_a_value_error():
    assert issubclass(InvalidAgentEntryError, ValueError)


@pytest.mark.unit
def test_settings_build_the_support_entry_plus_additional_agents():
    settings = make_settings(
        additional_agents=[
            {
                "agent_id": "sales-agent",
                "base_url": "http://sales-agent:8000",
                "declared_capabilities": ["knowledge.view"],
            }
        ]
    )
    registry = AgentRegistry.from_settings(settings)
    assert registry.get(SUPPORT) is not None
    sales = registry.get("sales-agent")
    assert sales is not None and sales.enabled is True
    assert sales.declared_capabilities == frozenset({"knowledge.view"})


@pytest.mark.unit
def test_settings_additional_agents_reject_extra_keys_and_bad_values():
    base = {
        "agent_id": "sales-agent",
        "base_url": "http://sales-agent:8000",
        "declared_capabilities": ["knowledge.view"],
    }
    with pytest.raises(ValidationError):
        make_settings(additional_agents=[{**base, "api_key": "x"}])
    with pytest.raises(ValidationError):
        make_settings(additional_agents=[{**base, "declared_capabilities": ["BAD"]}])
    with pytest.raises(ValidationError):
        make_settings(additional_agents=[{**base, "contract_version": "9.9"}])


@pytest.mark.unit
def test_additional_agent_cannot_reuse_the_support_id():
    settings = make_settings(
        additional_agents=[
            {
                "agent_id": SUPPORT,
                "base_url": "http://other:8000",
                "declared_capabilities": ["knowledge.view"],
            }
        ]
    )
    with pytest.raises(InvalidAgentEntryError):
        AgentRegistry.from_settings(settings)


@pytest.mark.unit
def test_production_settings_require_https_for_the_support_agent():
    with pytest.raises(ValidationError):
        make_settings(planner_environment="prod")
    make_settings(
        planner_environment="prod",
        customer_support_agent_url="https://customer-support-agent:8443",
    )


@pytest.mark.unit
def test_planner_environment_defaults_to_dev_and_rejects_unknown_values():
    assert make_settings().planner_environment == "dev"
    with pytest.raises(ValidationError):
        make_settings(planner_environment="staging")


@pytest.mark.unit
def test_describe_lists_entries_sorted_without_endpoints():
    registry = AgentRegistry(
        [entry(agent_id="zeta-agent"), entry(agent_id="alpha-agent", enabled=False)]
    )
    described = registry.describe(now_ms=1_000)
    assert [d.agent_id for d in described] == ["alpha-agent", "zeta-agent"]
    assert described[0].state == "disabled"
    assert described[1].state == "unknown"
    assert "sales-agent:8000" not in "".join(d.model_dump_json() for d in described)


@pytest.mark.unit
def test_registry_is_immutable_after_construction():
    registry = AgentRegistry([entry()])
    assert not hasattr(registry, "register")
    assert not hasattr(registry, "add")
