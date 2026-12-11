"""Support permission keys (Task 5.08, owner decision 2026-12-11) — RED first.

Only three keys are new (`support.view`, `support.create`, `support.update`); the
staff conversation and escalation APIs use existing catalogue keys. Migration
`0006_add_support_keys` seeds the keys and grants them to the existing system
roles in every organisation: Support Agent at assigned scope; Manager,
Administrator and Owner at tenant scope; Analyst none. Idempotent, reversible.
"""

import importlib
from types import SimpleNamespace

import pytest
from django.apps import apps

from core.tests.api_test_helpers import make_org
from permissions.catalogue import PERMISSION_KEYS
from permissions.roles import SYSTEM_ROLE_TEMPLATES
from permissions.scopes import Scope
from permissions.services import instantiate_system_roles

KEYS = ("support.view", "support.create", "support.update")
migration = importlib.import_module("permissions.migrations.0006_add_support_keys")
SCHEMA_EDITOR = SimpleNamespace(connection=SimpleNamespace(alias="default"))


def _grants(role_key):
    return SYSTEM_ROLE_TEMPLATES[role_key]["grants"]


@pytest.mark.unit
def test_catalogue_contains_the_three_support_keys():
    assert set(KEYS) <= PERMISSION_KEYS


@pytest.mark.unit
@pytest.mark.parametrize("key", KEYS)
def test_support_agent_template_grants_at_assigned_scope(key):
    assert _grants("support_agent")[key] == Scope.ASSIGNED


@pytest.mark.unit
@pytest.mark.parametrize("role", ["manager", "administrator", "owner"])
@pytest.mark.parametrize("key", KEYS)
def test_management_templates_grant_at_tenant_scope(role, key):
    assert _grants(role)[key] == Scope.TENANT


@pytest.mark.unit
@pytest.mark.parametrize("key", KEYS)
def test_analyst_template_has_no_support_key(key):
    assert key not in _grants("analyst")


@pytest.mark.django_db
def test_keys_are_seeded_as_active_rows():
    definition = apps.get_model("permissions", "PermissionDefinition")
    rows = {row.permission_key: row for row in definition.objects.filter(permission_key__in=KEYS)}
    assert set(rows) == set(KEYS)
    for key, row in rows.items():
        assert (row.resource, row.action) == tuple(key.split("."))
        assert row.is_active is True


def _support_grants(organisation):
    grant = apps.get_model("permissions", "RolePermissionGrant")
    return {
        (row.role.role_key, row.permission.permission_key): row.data_scope
        for row in grant.objects.filter(
            organisation=organisation, permission__permission_key__in=KEYS
        ).select_related("role", "permission")
    }


@pytest.mark.django_db
def test_migration_grants_existing_organisations_and_is_idempotent():
    organisation = make_org()
    instantiate_system_roles(organisation)
    grant = apps.get_model("permissions", "RolePermissionGrant")
    # As if the organisation pre-dated the keys.
    grant.objects.filter(organisation=organisation, permission__permission_key__in=KEYS).delete()
    migration.grant_to_system_roles(apps, SCHEMA_EDITOR)
    migration.grant_to_system_roles(apps, SCHEMA_EDITOR)
    granted = _support_grants(organisation)
    assert len(granted) == 12
    assert {granted[("support_agent", key)] for key in KEYS} == {"assigned"}
    for role in ("manager", "administrator", "owner"):
        assert {granted[(role, key)] for key in KEYS} == {"tenant"}
    assert not any(role == "analyst" for role, _ in granted)


@pytest.mark.django_db
def test_migration_reverse_removes_grants_then_keys_and_reseeds():
    organisation = make_org()
    instantiate_system_roles(organisation)
    migration.revoke_from_system_roles(apps, SCHEMA_EDITOR)
    assert _support_grants(organisation) == {}
    migration.unseed_keys(apps, SCHEMA_EDITOR)
    definition = apps.get_model("permissions", "PermissionDefinition")
    assert not definition.objects.filter(permission_key__in=KEYS).exists()
    migration.seed_keys(apps, SCHEMA_EDITOR)
    migration.seed_keys(apps, SCHEMA_EDITOR)  # idempotent
    assert definition.objects.filter(permission_key__in=KEYS).count() == 3
