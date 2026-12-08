"""Task 3.05 — System role template tests (pure, no database).

Written before the implementation (CLAUDE.md section 4, step 4). Until
`permissions/roles.py` exists, the import below fails with ModuleNotFoundError.
That is the expected red state.

Decisions these tests encode (proposal in Markdown, awaiting project-owner
approval; the owner may change any of them, and the tests change with them):

- R5: five system templates: owner, administrator, manager, support_agent,
  analyst.
- R6: `DELEGABLE_KEYS` comes from `permissions.catalogue`. Nothing re-declares it.
- R7: the owner template grants all 44 keys at tenant scope. Owner-only powers come
  from `OrganisationOwnership`, not from the role.
- Administrator excludes every `billing.*` key.
- Support agents work on assigned conversations and escalations only.
- Analysts have read-only analytics and conversation visibility.
"""

import pytest

from permissions.catalogue import DELEGABLE_KEYS, PERMISSION_CATALOGUE, PERMISSION_KEYS
from permissions.roles import SYSTEM_ROLE_KEYS, SYSTEM_ROLE_TEMPLATES
from permissions.scopes import Scope

EXPECTED_ROLE_KEYS = {"owner", "administrator", "manager", "support_agent", "analyst"}


def _grants(role_key):
    return SYSTEM_ROLE_TEMPLATES[role_key]["grants"]


@pytest.mark.unit
def test_system_role_keys_are_the_five_decided_templates():
    assert SYSTEM_ROLE_KEYS == EXPECTED_ROLE_KEYS
    assert set(SYSTEM_ROLE_TEMPLATES) == EXPECTED_ROLE_KEYS


@pytest.mark.unit
def test_every_template_has_a_name_and_description():
    for role_key, template in SYSTEM_ROLE_TEMPLATES.items():
        assert template["name"], role_key
        assert 0 < len(template["description"]) <= 255, role_key


@pytest.mark.unit
def test_every_granted_key_is_a_catalogue_key():
    for role_key in SYSTEM_ROLE_TEMPLATES:
        assert set(_grants(role_key)) <= PERMISSION_KEYS, role_key


@pytest.mark.unit
def test_every_granted_scope_is_a_valid_scope():
    valid_scopes = set(Scope.values)
    for role_key in SYSTEM_ROLE_TEMPLATES:
        assert set(_grants(role_key).values()) <= valid_scopes, role_key


@pytest.mark.unit
def test_owner_grants_all_44_keys_at_tenant_scope():
    owner = _grants("owner")
    assert set(owner) == PERMISSION_KEYS
    assert len(owner) == 44
    assert set(owner.values()) == {Scope.TENANT}


@pytest.mark.unit
def test_administrator_excludes_every_billing_key():
    administrator = _grants("administrator")
    assert not any(key.startswith("billing.") for key in administrator)
    assert set(administrator) == {key for key in PERMISSION_KEYS if not key.startswith("billing.")}


@pytest.mark.unit
def test_manager_has_team_operations_at_tenant_scope():
    manager = _grants("manager")
    assert manager["conversations.assign"] == Scope.TENANT
    assert manager["escalations.assign"] == Scope.TENANT
    assert manager["analytics.view"] == Scope.TENANT


@pytest.mark.unit
def test_support_agent_is_limited_to_assigned_conversations_and_escalations():
    support = _grants("support_agent")
    for key in (
        "conversations.view",
        "conversations.reply",
        "conversations.close",
        "escalations.view",
        "escalations.resolve",
    ):
        assert support[key] == Scope.ASSIGNED, key
    assert "conversations.assign" not in support
    assert "members.remove" not in support


@pytest.mark.unit
def test_analyst_is_read_only_analytics_and_conversation_visibility():
    assert _grants("analyst") == {
        "dashboard.view": Scope.TENANT,
        "analytics.view": Scope.TENANT,
        "conversations.view": Scope.TENANT,
    }


@pytest.mark.unit
def test_delegable_keys_are_derived_from_the_catalogue():
    expected = {entry["permission_key"] for entry in PERMISSION_CATALOGUE if entry["is_delegable"]}
    assert DELEGABLE_KEYS == expected
