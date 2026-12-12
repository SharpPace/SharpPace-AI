"""Task 3.04 — Platform permission catalogue tests (pure, no database).

Written before the implementation (CLAUDE.md section 4, step 4). Until
`permissions/catalogue.py` exists, the import below fails with
ModuleNotFoundError. That is the expected red state.

Decisions these tests encode (proposal in Markdown, awaiting project-owner
approval; the owner may change any of them, and the tests change with them):

- P4: keys are `<resource>.<action>`, split on the first dot. `knowledge.source_create`
  replaces the dotted `knowledge.source.create` form.
- P5: the canonical catalogue is 48 keys in `permissions/catalogue.py` (44 + knowledge.create P7-OD3 + three support.* keys, Phase 9).
- P6: `is_delegable=False` only for permissions.assign, roles.assign,
  billing.view, billing.manage. DELEGABLE_KEYS is derived from the catalogue.
- P3: risk levels. High: members.remove, roles.assign, permissions.assign,
  integrations.connect, integrations.disconnect, billing.manage. Medium: the
  eleven keys listed in the catalogue. Everything else is low.
"""

import re

import pytest

from permissions.catalogue import (
    DELEGABLE_KEYS,
    PERMISSION_CATALOGUE,
    PERMISSION_KEYS,
)

KEY_PATTERN = re.compile(r"^[a-z]+\.[a-z_]+$")

EXPECTED_NON_DELEGABLE = {
    "permissions.assign",
    "roles.assign",
    "billing.view",
    "billing.manage",
}

EXPECTED_HIGH_RISK = {
    "members.remove",
    "roles.assign",
    "permissions.assign",
    "integrations.connect",
    "integrations.disconnect",
    "billing.manage",
}

EXPECTED_MEDIUM_RISK = {
    "members.invite",
    "members.suspend",
    "groups.archive",
    "roles.archive",
    "agents.publish",
    "knowledge.archive",
    "conversations.export",
    "integrations.update",
    "analytics.export",
    "billing.view",
    "audit.view",
}


def _by_key():
    return {entry["permission_key"]: entry for entry in PERMISSION_CATALOGUE}


@pytest.mark.unit
def test_catalogue_has_exactly_48_keys():
    # 45 after P7-OD3 (knowledge.create); 48 after Phase 9 (support.view, support.create, support.update).
    assert len(PERMISSION_CATALOGUE) == 48
    assert len(PERMISSION_KEYS) == 48


@pytest.mark.unit
def test_keys_are_unique():
    keys = [entry["permission_key"] for entry in PERMISSION_CATALOGUE]
    assert len(keys) == len(set(keys))


@pytest.mark.unit
def test_every_key_is_resource_dot_action():
    for key in PERMISSION_KEYS:
        assert KEY_PATTERN.match(key), key


@pytest.mark.unit
def test_dotted_knowledge_source_create_form_is_not_used():
    assert "knowledge.source.create" not in PERMISSION_KEYS
    assert "knowledge.source_create" in PERMISSION_KEYS


@pytest.mark.unit
def test_resource_and_action_are_derived_from_key():
    for entry in PERMISSION_CATALOGUE:
        resource, action = entry["permission_key"].split(".", 1)
        assert entry["resource"] == resource
        assert entry["action"] == action


@pytest.mark.unit
def test_field_lengths_fit_model_constraints():
    for entry in PERMISSION_CATALOGUE:
        assert len(entry["permission_key"]) <= 100
        assert len(entry["resource"]) <= 50
        assert len(entry["action"]) <= 50
        assert 0 < len(entry["description"]) <= 255


@pytest.mark.unit
def test_every_entry_is_active():
    assert all(entry["is_active"] is True for entry in PERMISSION_CATALOGUE)


@pytest.mark.unit
def test_non_delegable_keys_are_exactly_the_four_protected_keys():
    non_delegable = {
        entry["permission_key"] for entry in PERMISSION_CATALOGUE if not entry["is_delegable"]
    }
    assert non_delegable == EXPECTED_NON_DELEGABLE


@pytest.mark.unit
def test_delegable_keys_excludes_the_four_protected_keys():
    assert DELEGABLE_KEYS == PERMISSION_KEYS - EXPECTED_NON_DELEGABLE
    assert EXPECTED_NON_DELEGABLE.isdisjoint(DELEGABLE_KEYS)


@pytest.mark.unit
def test_high_risk_keys_match_decision_p3():
    high = {key for key, entry in _by_key().items() if entry["risk_level"] == "high"}
    assert high == EXPECTED_HIGH_RISK


@pytest.mark.unit
def test_medium_risk_keys_match_decision_p3():
    medium = {key for key, entry in _by_key().items() if entry["risk_level"] == "medium"}
    assert medium == EXPECTED_MEDIUM_RISK


@pytest.mark.unit
def test_every_other_key_is_low_risk():
    expected_low = PERMISSION_KEYS - EXPECTED_HIGH_RISK - EXPECTED_MEDIUM_RISK
    low = {key for key, entry in _by_key().items() if entry["risk_level"] == "low"}
    assert low == expected_low


@pytest.mark.unit
def test_is_sensitive_is_true_exactly_when_risk_is_not_low():
    for entry in PERMISSION_CATALOGUE:
        assert entry["is_sensitive"] is (entry["risk_level"] != "low"), entry["permission_key"]


@pytest.mark.unit
def test_every_risk_level_is_a_valid_choice():
    assert {entry["risk_level"] for entry in PERMISSION_CATALOGUE} <= {"low", "medium", "high"}


@pytest.mark.unit
def test_unknown_key_is_not_in_catalogue():
    assert "agents.teleport" not in PERMISSION_KEYS
