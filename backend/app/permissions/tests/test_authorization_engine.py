"""Task 3.11 — authorization engine tests (E1, E2, E5).

Written before the implementation (CLAUDE.md section 4, step 4). Until
`has_tenant_permission`, `get_effective_permissions` and `get_capability_document`
exist in `permissions.services`, the import below fails with ImportError. That is
the expected red state.

Decisions these tests encode (proposal in Markdown, awaiting project-owner
approval; the owner may change any of them, and the tests change with them):

- E1: `has_tenant_permission(*, membership, permission_key, obj=None)` is the single
  tenant check. It fails closed when the membership or its organisation is not
  active. With no object it passes when a scope is held. With an object it passes
  only when the object is in the membership's organisation and satisfies a held
  scope.
- E2: `get_effective_permissions(membership)` returns a frozenset of keys.
  `get_capability_document(membership)` returns exactly four keys:
  organisation_id and membership_id (public UUIDs), a sorted permission list, and
  the authorization version. An inactive membership returns an empty document.
- E5: no administrative bypass. With no membership there is no tenant permission,
  for any user. The engine takes no user argument, so platform status cannot reach it.
"""

import pytest
from django.apps import apps

from permissions.models import MembershipRole
from permissions.scopes import Scope
from permissions.services import (
    get_capability_document,
    get_effective_permissions,
    has_tenant_permission,
)
from permissions.tests.helpers import filler_role, grant_scope

ANALYST_KEYS = frozenset({"dashboard.view", "analytics.view", "conversations.view"})


def _fresh(membership):
    membership_model = apps.get_model("organisations", "OrganisationMembership")
    return membership_model.objects.get(pk=membership.pk)


# --- E1: membership-level check -----------------------------------------------


@pytest.mark.django_db
def test_active_holder_passes_the_check(make_org, make_member):
    org = make_org()
    member = make_member(org)
    grant_scope(org, member, "analytics.view", Scope.TENANT)
    assert has_tenant_permission(membership=member, permission_key="analytics.view") is True


@pytest.mark.django_db
def test_unheld_key_is_refused(make_org, make_member):
    org = make_org()
    member = make_member(org)
    grant_scope(org, member, "analytics.view", Scope.TENANT)
    assert has_tenant_permission(membership=member, permission_key="members.view") is False


@pytest.mark.django_db
def test_suspended_membership_is_refused_even_with_a_grant(make_org, make_member):
    org = make_org()
    member = make_member(org, status="suspended")
    grant_scope(org, member, "analytics.view", Scope.TENANT)
    assert has_tenant_permission(membership=member, permission_key="analytics.view") is False


@pytest.mark.django_db
@pytest.mark.parametrize("org_status", ["suspended", "closed"])
def test_inactive_organisation_is_refused_even_with_a_grant(make_org, make_member, org_status):
    org = make_org()
    member = make_member(org)
    grant_scope(org, member, "analytics.view", Scope.TENANT)
    apps.get_model("organisations", "Organisation").objects.filter(pk=org.pk).update(
        status=org_status
    )
    assert (
        has_tenant_permission(membership=_fresh(member), permission_key="analytics.view") is False
    )


@pytest.mark.django_db
def test_missing_membership_is_refused():
    # E5: the engine takes no user argument. No membership means no tenant permission.
    assert has_tenant_permission(membership=None, permission_key="members.view") is False


@pytest.mark.django_db
def test_unknown_permission_key_is_refused(make_org, make_member):
    org = make_org()
    member = make_member(org)
    grant_scope(org, member, "analytics.view", Scope.TENANT)
    assert has_tenant_permission(membership=member, permission_key="no.such.key") is False


# --- E1: object-level check ---------------------------------------------------


@pytest.mark.django_db
def test_tenant_scope_passes_for_an_object_in_the_same_organisation(make_org, make_member):
    org = make_org()
    actor, other = make_member(org), make_member(org)
    grant_scope(org, actor, "conversations.view", Scope.TENANT)
    obj = MembershipRole.objects.create(organisation=org, membership=other, role=filler_role(org))
    assert (
        has_tenant_permission(membership=actor, permission_key="conversations.view", obj=obj)
        is True
    )


@pytest.mark.django_db
def test_tenant_scope_refuses_an_object_from_another_organisation(make_org, make_member):
    acme = make_org("Acme Retail", "acme-retail")
    globex = make_org("Globex", "globex")
    actor = make_member(acme)
    grant_scope(acme, actor, "conversations.view", Scope.TENANT)
    foreign = MembershipRole.objects.create(
        organisation=globex, membership=make_member(globex), role=filler_role(globex)
    )
    assert (
        has_tenant_permission(membership=actor, permission_key="conversations.view", obj=foreign)
        is False
    )


@pytest.mark.django_db
def test_own_scope_passes_for_the_membership_itself_via_pk(make_org, make_member):
    org = make_org()
    actor, other = make_member(org), make_member(org)
    grant_scope(org, actor, "members.view", Scope.OWN)
    assert has_tenant_permission(membership=actor, permission_key="members.view", obj=actor) is True
    assert (
        has_tenant_permission(membership=actor, permission_key="members.view", obj=other) is False
    )


@pytest.mark.django_db
def test_own_scope_via_fk_field_matches_rows_about_the_member(make_org, make_member, monkeypatch):
    monkeypatch.setattr(MembershipRole, "SCOPE_OWN_FIELD", "membership", raising=False)
    org = make_org()
    actor, other = make_member(org), make_member(org)
    grant_scope(org, actor, "conversations.view", Scope.OWN)
    about_actor = MembershipRole.objects.create(
        organisation=org, membership=actor, role=filler_role(org)
    )
    about_other = MembershipRole.objects.create(
        organisation=org, membership=other, role=filler_role(org)
    )
    check = {"membership": actor, "permission_key": "conversations.view"}
    assert has_tenant_permission(obj=about_actor, **check) is True
    assert has_tenant_permission(obj=about_other, **check) is False


@pytest.mark.django_db
def test_assigned_scope_via_fk_field_matches_rows_the_member_granted(
    make_org, make_member, monkeypatch
):
    monkeypatch.setattr(MembershipRole, "SCOPE_ASSIGNED_FIELD", "granted_by", raising=False)
    org = make_org()
    actor, other = make_member(org), make_member(org)
    grant_scope(org, actor, "conversations.view", Scope.ASSIGNED)
    granted_by_actor = MembershipRole.objects.create(
        organisation=org, membership=other, role=filler_role(org), granted_by=actor
    )
    granted_by_other = MembershipRole.objects.create(
        organisation=org, membership=other, role=filler_role(org), granted_by=other
    )
    check = {"membership": actor, "permission_key": "conversations.view"}
    assert has_tenant_permission(obj=granted_by_actor, **check) is True
    assert has_tenant_permission(obj=granted_by_other, **check) is False


@pytest.mark.django_db
def test_own_scope_on_a_model_without_a_declared_field_fails_closed(make_org, make_member):
    org = make_org()
    actor = make_member(org)
    grant_scope(org, actor, "conversations.view", Scope.OWN)
    obj = filler_role(org)
    assert not hasattr(type(obj), "SCOPE_OWN_FIELD")
    assert (
        has_tenant_permission(membership=actor, permission_key="conversations.view", obj=obj)
        is False
    )


@pytest.mark.django_db
def test_object_check_is_refused_for_a_suspended_membership(make_org, make_member):
    org = make_org()
    actor = make_member(org, status="suspended")
    grant_scope(org, actor, "conversations.view", Scope.TENANT)
    obj = MembershipRole.objects.create(organisation=org, membership=actor, role=filler_role(org))
    assert (
        has_tenant_permission(membership=actor, permission_key="conversations.view", obj=obj)
        is False
    )


# --- E2: effective permissions and capability document -----------------------


@pytest.mark.django_db
def test_effective_permissions_is_a_frozenset_of_held_keys(make_org, make_member, system_roles):
    org = make_org()
    member = make_member(org)
    MembershipRole.objects.create(
        organisation=org, membership=member, role=system_roles(org)["analyst"]
    )
    result = get_effective_permissions(member)
    assert isinstance(result, frozenset)
    assert result == ANALYST_KEYS


@pytest.mark.django_db
def test_effective_permissions_is_empty_when_inactive(make_org, make_member, system_roles):
    org = make_org()
    member = make_member(org, status="suspended")
    MembershipRole.objects.create(
        organisation=org, membership=member, role=system_roles(org)["analyst"]
    )
    assert get_effective_permissions(member) == frozenset()


@pytest.mark.django_db
def test_capability_document_for_an_active_member(make_org, make_member, system_roles):
    org = make_org()
    member = make_member(org)
    MembershipRole.objects.create(
        organisation=org, membership=member, role=system_roles(org)["analyst"]
    )
    document = get_capability_document(member)
    assert document == {
        "organisation_id": str(org.public_id),
        "membership_id": str(member.public_id),
        "permissions": sorted(ANALYST_KEYS),
        "version": member.authorization_version,
    }


@pytest.mark.django_db
def test_capability_document_for_an_inactive_member_is_empty(make_org, make_member):
    org = make_org()
    member = make_member(org, status="suspended")
    assert get_capability_document(member) == {
        "organisation_id": None,
        "membership_id": None,
        "permissions": [],
        "version": None,
    }
