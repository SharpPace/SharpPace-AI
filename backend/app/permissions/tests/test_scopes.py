"""Task 3.07 — scopes_for tests (SC1, SC2).

Written before the implementation (CLAUDE.md section 4, step 4). Until
`scopes_for` exists in `permissions.services`, the import below fails with
ImportError. That is the expected red state.

Decisions these tests encode (proposal in Markdown, awaiting project-owner
approval; the owner may change any of them, and the tests change with them):

- SC1: `Scope` has four values: tenant, team, assigned, own.
- SC2: `scopes_for(membership, permission_key)` returns the set of scopes the
  membership holds for one permission key. It is the union across all of the
  membership's effective roles. It is empty for an unheld key, a suspended
  membership, a suspended organisation, or a revoked assignment.
"""

import pytest
from django.apps import apps

from permissions.models import MembershipRole
from permissions.scopes import Scope
from permissions.services import scopes_for


def _fresh(membership):
    membership_model = apps.get_model("organisations", "OrganisationMembership")
    return membership_model.objects.get(pk=membership.pk)


@pytest.mark.unit
def test_scope_values_are_the_four_decided_scopes():
    assert set(Scope.values) == {"tenant", "team", "assigned", "own"}


@pytest.mark.django_db
def test_scopes_for_a_held_key_returns_its_scope(make_org, make_member, system_roles):
    org = make_org()
    roles = system_roles(org)
    member = make_member(org)
    MembershipRole.objects.create(organisation=org, membership=member, role=roles["analyst"])
    assert scopes_for(member, "analytics.view") == {Scope.TENANT}


@pytest.mark.django_db
def test_scopes_for_an_unheld_key_is_empty(make_org, make_member, system_roles):
    org = make_org()
    roles = system_roles(org)
    member = make_member(org)
    MembershipRole.objects.create(organisation=org, membership=member, role=roles["analyst"])
    assert scopes_for(member, "conversations.reply") == set()


@pytest.mark.django_db
def test_scopes_for_unions_scopes_across_roles(make_org, make_member, system_roles):
    org = make_org()
    roles = system_roles(org)
    member = make_member(org)
    # analyst grants conversations.view at tenant scope; support_agent at assigned scope.
    MembershipRole.objects.create(organisation=org, membership=member, role=roles["analyst"])
    MembershipRole.objects.create(organisation=org, membership=member, role=roles["support_agent"])
    assert scopes_for(member, "conversations.view") == {Scope.TENANT, Scope.ASSIGNED}


@pytest.mark.django_db
def test_scopes_for_ignores_other_permission_keys(make_org, make_member, system_roles):
    org = make_org()
    roles = system_roles(org)
    member = make_member(org)
    MembershipRole.objects.create(organisation=org, membership=member, role=roles["analyst"])
    assert scopes_for(member, "dashboard.view") == {Scope.TENANT}
    assert scopes_for(member, "analytics.view") == {Scope.TENANT}
    assert scopes_for(member, "audit.view") == set()


@pytest.mark.django_db
def test_suspended_membership_holds_no_scopes(make_org, make_member, system_roles):
    org = make_org()
    roles = system_roles(org)
    member = make_member(org, status="suspended")
    MembershipRole.objects.create(organisation=org, membership=member, role=roles["analyst"])
    assert scopes_for(member, "analytics.view") == set()


@pytest.mark.django_db
def test_suspended_organisation_holds_no_scopes(make_org, make_member, system_roles):
    org = make_org()
    roles = system_roles(org)
    member = make_member(org)
    MembershipRole.objects.create(organisation=org, membership=member, role=roles["analyst"])
    apps.get_model("organisations", "Organisation").objects.filter(pk=org.pk).update(
        status="suspended"
    )
    assert scopes_for(_fresh(member), "analytics.view") == set()


@pytest.mark.django_db
def test_revoked_assignment_holds_no_scopes(make_org, make_member, system_roles):
    org = make_org()
    roles = system_roles(org)
    member = make_member(org)
    MembershipRole.objects.create(
        organisation=org,
        membership=member,
        role=roles["analyst"],
        status=MembershipRole.Status.REVOKED,
    )
    assert scopes_for(member, "analytics.view") == set()
