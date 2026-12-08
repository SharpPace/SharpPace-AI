"""Task 3.06 — effective_grants engine tests (A6, PW6).

Written before the implementation (CLAUDE.md section 4, step 4). Until
`permissions.services.effective_grants` exists, the import below fails with
ImportError. That is the expected red state.

Decisions these tests encode (proposal in Markdown, awaiting project-owner
approval; the owner may change any of them, and the tests change with them):

- A6: `effective_grants(membership)` returns the active (permission_key, scope)
  pairs for a membership. It is the union of direct role assignments and
  group-inherited roles. It returns nothing unless the membership, its
  organisation, the role, the group and the PermissionDefinition are all active.
  Revoked assignments are excluded. Rows are filtered by the membership's own
  organisation, so a row in another tenant never leaks in.
"""

import pytest
from django.apps import apps

from permissions.models import (
    GroupMembership,
    GroupRole,
    MembershipRole,
    PermissionDefinition,
    TenantGroup,
    TenantRole,
)
from permissions.roles import SYSTEM_ROLE_TEMPLATES
from permissions.scopes import Scope
from permissions.services import effective_grants


def _pairs(role_key):
    return {(key, scope) for key, scope in SYSTEM_ROLE_TEMPLATES[role_key]["grants"].items()}


def _fresh(membership):
    membership_model = apps.get_model("organisations", "OrganisationMembership")
    return membership_model.objects.get(pk=membership.pk)


@pytest.mark.django_db
def test_membership_without_roles_has_no_grants(make_org, make_member):
    org = make_org()
    assert effective_grants(make_member(org)) == set()


@pytest.mark.django_db
def test_direct_role_yields_its_permission_scope_pairs(make_org, make_member, system_roles):
    org = make_org()
    roles = system_roles(org)
    member = make_member(org)
    MembershipRole.objects.create(organisation=org, membership=member, role=roles["analyst"])
    assert effective_grants(member) == _pairs("analyst")


@pytest.mark.django_db
def test_group_inherited_role_yields_its_pairs(make_org, make_member, system_roles):
    org = make_org()
    roles = system_roles(org)
    member = make_member(org)
    group = TenantGroup.objects.create(organisation=org, name="Ops")
    GroupMembership.objects.create(organisation=org, group=group, membership=member)
    GroupRole.objects.create(organisation=org, group=group, role=roles["manager"])
    assert effective_grants(member) == _pairs("manager")


@pytest.mark.django_db
def test_direct_and_group_inherited_roles_are_unioned(make_org, make_member, system_roles):
    org = make_org()
    roles = system_roles(org)
    member = make_member(org)
    MembershipRole.objects.create(organisation=org, membership=member, role=roles["analyst"])
    group = TenantGroup.objects.create(organisation=org, name="Ops")
    GroupMembership.objects.create(organisation=org, group=group, membership=member)
    GroupRole.objects.create(organisation=org, group=group, role=roles["support_agent"])
    assert effective_grants(member) == _pairs("analyst") | _pairs("support_agent")


@pytest.mark.django_db
def test_revoked_direct_assignment_yields_nothing(make_org, make_member, system_roles):
    org = make_org()
    roles = system_roles(org)
    member = make_member(org)
    MembershipRole.objects.create(
        organisation=org,
        membership=member,
        role=roles["analyst"],
        status=MembershipRole.Status.REVOKED,
    )
    assert effective_grants(member) == set()


@pytest.mark.django_db
def test_suspended_membership_yields_nothing(make_org, make_member, system_roles):
    org = make_org()
    roles = system_roles(org)
    member = make_member(org, status="suspended")
    MembershipRole.objects.create(organisation=org, membership=member, role=roles["analyst"])
    assert effective_grants(member) == set()


@pytest.mark.django_db
def test_suspended_organisation_yields_nothing(make_org, make_member, system_roles):
    org = make_org()
    roles = system_roles(org)
    member = make_member(org)
    MembershipRole.objects.create(organisation=org, membership=member, role=roles["analyst"])
    organisation_model = apps.get_model("organisations", "Organisation")
    organisation_model.objects.filter(pk=org.pk).update(status="suspended")
    assert effective_grants(_fresh(member)) == set()


@pytest.mark.django_db
def test_archived_group_role_is_excluded_but_direct_role_remains(
    make_org, make_member, system_roles
):
    org = make_org()
    roles = system_roles(org)
    member = make_member(org)
    MembershipRole.objects.create(organisation=org, membership=member, role=roles["analyst"])
    group = TenantGroup.objects.create(
        organisation=org, name="Ops", status=TenantGroup.Status.ARCHIVED
    )
    GroupMembership.objects.create(organisation=org, group=group, membership=member)
    GroupRole.objects.create(organisation=org, group=group, role=roles["manager"])
    assert effective_grants(member) == _pairs("analyst")


@pytest.mark.django_db
def test_archived_role_yields_nothing(make_org, make_member, system_roles):
    org = make_org()
    roles = system_roles(org)
    member = make_member(org)
    MembershipRole.objects.create(organisation=org, membership=member, role=roles["analyst"])
    TenantRole.objects.filter(pk=roles["analyst"].pk).update(status=TenantRole.Status.ARCHIVED)
    assert effective_grants(member) == set()


@pytest.mark.django_db
def test_inactive_permission_definition_is_excluded(make_org, make_member, system_roles):
    org = make_org()
    roles = system_roles(org)
    member = make_member(org)
    MembershipRole.objects.create(organisation=org, membership=member, role=roles["analyst"])
    PermissionDefinition.objects.filter(permission_key="dashboard.view").update(is_active=False)
    grants = effective_grants(member)
    assert all(key != "dashboard.view" for key, _scope in grants)
    assert ("analytics.view", Scope.TENANT) in grants


@pytest.mark.django_db
def test_missing_membership_yields_nothing():
    assert effective_grants(None) == set()


@pytest.mark.django_db
def test_assignment_row_in_another_tenant_never_leaks_into_this_one(
    make_org, make_member, system_roles
):
    acme = make_org("Acme Retail", "acme-retail")
    globex = make_org("Globex", "globex")
    acme_roles = system_roles(acme)
    globex_roles = system_roles(globex)
    member = make_member(acme)
    # A row that names this membership but claims the other tenant. Creating it bypasses clean().
    MembershipRole.objects.create(
        organisation=globex, membership=member, role=globex_roles["owner"]
    )
    MembershipRole.objects.create(organisation=acme, membership=member, role=acme_roles["analyst"])
    assert effective_grants(member) == _pairs("analyst")
