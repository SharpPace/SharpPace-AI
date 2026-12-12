"""Task 3.05 — instantiate_system_roles service tests.

Written before the implementation (CLAUDE.md section 4, step 4). Until
`permissions.services.instantiate_system_roles` exists, the import below fails
with ModuleNotFoundError. That is the expected red state.

Decisions these tests encode (proposal in Markdown, awaiting project-owner
approval; the owner may change any of them, and the tests change with them):

- R5: `instantiate_system_roles(organisation)` creates one `TenantRole` per
  template (`is_system=True`) with its grants. It is idempotent: a role that
  already exists for the tenant is reused, and its grants are not duplicated.
- Tenants are isolated: instantiating for one organisation does not touch another.
"""

import pytest

from permissions.models import RolePermissionGrant, TenantRole
from permissions.roles import SYSTEM_ROLE_TEMPLATES
from permissions.services import instantiate_system_roles


def _total_grants():
    return sum(len(template["grants"]) for template in SYSTEM_ROLE_TEMPLATES.values())


@pytest.mark.django_db
def test_creates_five_system_roles_for_the_organisation(make_org):
    org = make_org()
    roles = instantiate_system_roles(org)
    assert len(roles) == 5
    stored = TenantRole.objects.filter(organisation=org)
    assert set(stored.values_list("role_key", flat=True)) == set(SYSTEM_ROLE_TEMPLATES)
    assert all(role.is_system for role in stored)


@pytest.mark.django_db
def test_created_roles_use_template_names_and_descriptions(make_org):
    org = make_org()
    instantiate_system_roles(org)
    for role_key, template in SYSTEM_ROLE_TEMPLATES.items():
        role = TenantRole.objects.get(organisation=org, role_key=role_key)
        assert role.name == template["name"]
        assert role.description == template["description"]


@pytest.mark.django_db
def test_creates_every_template_grant_for_the_organisation(make_org):
    org = make_org()
    instantiate_system_roles(org)
    stored = RolePermissionGrant.objects.filter(organisation=org)
    assert stored.count() == _total_grants()
    owner = TenantRole.objects.get(organisation=org, role_key="owner")
    assert RolePermissionGrant.objects.filter(role=owner).count() == 48


@pytest.mark.django_db
def test_grants_carry_the_template_scope(make_org):
    org = make_org()
    instantiate_system_roles(org)
    support = TenantRole.objects.get(organisation=org, role_key="support_agent")
    scopes = dict(
        RolePermissionGrant.objects.filter(role=support).values_list(
            "permission__permission_key", "data_scope"
        )
    )
    assert scopes == SYSTEM_ROLE_TEMPLATES["support_agent"]["grants"]


@pytest.mark.django_db
def test_second_call_is_idempotent(make_org):
    org = make_org()
    first = instantiate_system_roles(org)
    second = instantiate_system_roles(org)
    assert {role.public_id for role in first} == {role.public_id for role in second}
    assert TenantRole.objects.filter(organisation=org).count() == 5
    assert RolePermissionGrant.objects.filter(organisation=org).count() == _total_grants()


@pytest.mark.django_db
def test_existing_role_is_reused_without_duplicating_its_grants(make_org):
    org = make_org()
    pre_existing = TenantRole.objects.create(
        organisation=org, name="Analyst", role_key="analyst", is_system=True
    )
    roles = instantiate_system_roles(org)
    analysts = [role for role in roles if role.role_key == "analyst"]
    assert analysts == [pre_existing]
    assert TenantRole.objects.filter(organisation=org, role_key="analyst").count() == 1
    assert RolePermissionGrant.objects.filter(role=pre_existing).count() == 0


@pytest.mark.django_db
def test_instantiation_does_not_touch_another_organisation(make_org):
    acme = make_org("Acme Retail", "acme-retail")
    globex = make_org("Globex", "globex")
    instantiate_system_roles(acme)
    instantiate_system_roles(globex)
    assert TenantRole.objects.filter(organisation=acme).count() == 5
    assert TenantRole.objects.filter(organisation=globex).count() == 5
    assert RolePermissionGrant.objects.filter(organisation=acme).count() == _total_grants()
    assert RolePermissionGrant.objects.filter(organisation=globex).count() == _total_grants()
