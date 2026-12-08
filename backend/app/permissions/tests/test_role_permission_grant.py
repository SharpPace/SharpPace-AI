"""Task 3.05 — RolePermissionGrant model tests.

Written before the implementation (CLAUDE.md section 4, step 4). Until
`RolePermissionGrant` exists in `permissions.models`, the import below fails with
ImportError. That is the expected red state.

Decisions these tests encode (proposal in Markdown, awaiting project-owner
approval; the owner may change any of them, and the tests change with them):

- R3: `RolePermissionGrant` has `public_id`, `organisation` FK CASCADE (related
  "role_grants"), `role` FK CASCADE (related "grants"), `permission` FK PROTECT
  (related "grants"), `data_scope` (`Scope`, default tenant, CHECK). `clean()`
  rejects a role that belongs to another organisation.
- R4: unique on `(organisation, role, permission, data_scope)`. The same
  permission may be granted at several scopes on one role (PW6).
"""

import pytest
from django.apps import apps
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models.deletion import CASCADE, PROTECT, ProtectedError

from permissions.models import PermissionDefinition, RolePermissionGrant, TenantRole
from permissions.scopes import Scope


def _role(org, role_key="support"):
    return TenantRole.objects.create(organisation=org, name=role_key.title(), role_key=role_key)


def _permission(key="dashboard.view"):
    return PermissionDefinition.objects.get(permission_key=key)


def _grant(org, role, permission, **overrides):
    values = {"organisation": org, "role": role, "permission": permission}
    values.update(overrides)
    return RolePermissionGrant.objects.create(**values)


@pytest.mark.unit
def test_foreign_keys_have_decided_on_delete_rules():
    role_fk = RolePermissionGrant._meta.get_field("role")
    permission_fk = RolePermissionGrant._meta.get_field("permission")
    organisation_fk = RolePermissionGrant._meta.get_field("organisation")
    assert role_fk.remote_field.on_delete is CASCADE
    assert role_fk.remote_field.related_name == "grants"
    assert permission_fk.remote_field.on_delete is PROTECT
    assert permission_fk.remote_field.related_name == "grants"
    assert organisation_fk.remote_field.on_delete is CASCADE
    assert organisation_fk.remote_field.related_name == "role_grants"


@pytest.mark.unit
def test_data_scope_defaults_to_tenant_and_uses_scope_choices():
    field = RolePermissionGrant._meta.get_field("data_scope")
    assert field.default == Scope.TENANT
    assert {value for value, _ in field.choices} == {"tenant", "team", "assigned", "own"}


@pytest.mark.unit
def test_declared_constraints_and_index_names():
    constraint_names = {constraint.name for constraint in RolePermissionGrant._meta.constraints}
    assert {"role_permission_grant_unique", "role_permission_grant_scope_valid"} <= (
        constraint_names
    )
    index_names = {index.name for index in RolePermissionGrant._meta.indexes}
    assert "role_grant_org_role_idx" in index_names


@pytest.mark.django_db
def test_defaults_to_tenant_scope(make_org):
    org = make_org()
    grant = _grant(org, _role(org), _permission())
    assert grant.data_scope == Scope.TENANT


@pytest.mark.django_db
def test_scope_check_rejects_unknown_value(make_org):
    org = make_org()
    with pytest.raises(IntegrityError), transaction.atomic():
        _grant(org, _role(org), _permission(), data_scope="global")


@pytest.mark.django_db
def test_same_role_permission_scope_is_unique(make_org):
    org = make_org()
    role = _role(org)
    _grant(org, role, _permission())
    with pytest.raises(IntegrityError), transaction.atomic():
        _grant(org, role, _permission())


@pytest.mark.django_db
def test_same_permission_may_be_granted_at_several_scopes(make_org):
    org = make_org()
    role = _role(org)
    _grant(org, role, _permission("conversations.view"), data_scope=Scope.ASSIGNED)
    _grant(org, role, _permission("conversations.view"), data_scope=Scope.TENANT)
    assert RolePermissionGrant.objects.filter(role=role).count() == 2


@pytest.mark.django_db
def test_clean_rejects_role_from_another_organisation(make_org):
    acme = make_org("Acme Retail", "acme-retail")
    globex = make_org("Globex", "globex")
    foreign_role = _role(acme)
    grant = RolePermissionGrant(organisation=globex, role=foreign_role, permission=_permission())
    with pytest.raises(ValidationError):
        grant.clean()


@pytest.mark.django_db
def test_clean_accepts_role_from_the_same_organisation(make_org):
    org = make_org()
    grant = RolePermissionGrant(organisation=org, role=_role(org), permission=_permission())
    grant.clean()


@pytest.mark.django_db
def test_referenced_permission_cannot_be_deleted(make_org):
    org = make_org()
    permission = _permission()
    _grant(org, _role(org), permission)
    with pytest.raises(ProtectedError):
        permission.delete()


@pytest.mark.django_db
def test_deleting_a_role_cascades_to_its_grants(make_org):
    org = make_org()
    role = _role(org)
    _grant(org, role, _permission())
    role.delete()
    assert RolePermissionGrant.objects.filter(organisation=org).count() == 0


@pytest.mark.django_db
def test_deleting_an_organisation_cascades_to_its_grants(make_org):
    org = make_org()
    _grant(org, _role(org), _permission())
    organisation_model = apps.get_model("organisations", "Organisation")
    organisation_model.objects.filter(pk=org.pk).delete()
    assert RolePermissionGrant.objects.count() == 0
