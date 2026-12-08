"""Task 3.07 — apply_scope tests (SC3, SC4, SC5).

Written before the implementation (CLAUDE.md section 4, step 4). Until
`apply_scope` exists in `permissions.services`, the import below fails with
ImportError. That is the expected red state.

Decisions these tests encode (proposal in Markdown, awaiting project-owner
approval; the owner may change any of them, and the tests change with them):

- SC3: `apply_scope(*, membership, permission_key, queryset)` restricts a queryset
  the caller has already tenant-filtered. `tenant` returns it whole. `own` and
  `assigned` return the OR-union of their filters. No scope, or only an unsupported
  one, returns `queryset.none()`. The result is never wider than the input.
- SC4: a model declares `SCOPE_OWN_FIELD` and `SCOPE_ASSIGNED_FIELD`. A value of
  "pk" means the row is the membership itself (`OrganisationMembership`). Any other
  value is a foreign key to the membership. A missing declaration fails closed.
- SC5: `team` is not resolved until Phase 9. It matches nothing.

Test setup: `MembershipRole` has no scope fields in the code. Where an FK-based
branch is tested, the test sets the attribute with `monkeypatch` and restores it
afterwards. `OrganisationMembership` declares `SCOPE_OWN_FIELD = "pk"` in the code,
so that branch is tested without patching.
"""

import pytest
from django.apps import apps

from permissions.models import MembershipRole
from permissions.scopes import Scope
from permissions.services import apply_scope
from permissions.tests.helpers import filler_role, grant_scope


def _rows_queryset(org):
    return MembershipRole.objects.filter(organisation=org)


@pytest.mark.unit
def test_team_scope_is_not_resolved_until_phase_nine():
    assert Scope.TEAM == "team"


@pytest.mark.django_db
def test_tenant_scope_returns_the_whole_queryset(make_org, make_member):
    org = make_org()
    actor, other = make_member(org), make_member(org)
    grant_scope(org, actor, "conversations.view", Scope.TENANT)
    MembershipRole.objects.create(organisation=org, membership=other, role=filler_role(org))
    queryset = _rows_queryset(org)
    result = apply_scope(membership=actor, permission_key="conversations.view", queryset=queryset)
    assert set(result) == set(queryset)


@pytest.mark.django_db
def test_no_grant_returns_nothing(make_org, make_member):
    org = make_org()
    actor = make_member(org)
    MembershipRole.objects.create(organisation=org, membership=actor, role=filler_role(org))
    result = apply_scope(
        membership=actor, permission_key="conversations.view", queryset=_rows_queryset(org)
    )
    assert not result.exists()


@pytest.mark.django_db
def test_team_scope_returns_nothing(make_org, make_member):
    org = make_org()
    actor = make_member(org)
    grant_scope(org, actor, "conversations.view", Scope.TEAM)
    result = apply_scope(
        membership=actor, permission_key="conversations.view", queryset=_rows_queryset(org)
    )
    assert not result.exists()


@pytest.mark.django_db
def test_tenant_scope_wins_over_narrower_scopes(make_org, make_member, monkeypatch):
    monkeypatch.setattr(MembershipRole, "SCOPE_OWN_FIELD", "membership", raising=False)
    org = make_org()
    actor, other = make_member(org), make_member(org)
    grant_scope(org, actor, "conversations.view", Scope.OWN)
    grant_scope(org, actor, "conversations.view", Scope.TENANT)
    MembershipRole.objects.create(organisation=org, membership=other, role=filler_role(org))
    queryset = _rows_queryset(org)
    result = apply_scope(membership=actor, permission_key="conversations.view", queryset=queryset)
    assert set(result) == set(queryset)


@pytest.mark.django_db
def test_own_scope_on_organisation_membership_filters_to_self(make_org, make_member):
    org = make_org()
    actor, other = make_member(org), make_member(org)
    grant_scope(org, actor, "members.view", Scope.OWN)
    membership_queryset = apps.get_model("organisations", "OrganisationMembership").objects.filter(
        organisation=org
    )
    result = apply_scope(
        membership=actor, permission_key="members.view", queryset=membership_queryset
    )
    assert set(result) == {actor}
    assert other not in result


@pytest.mark.django_db
def test_own_scope_on_fk_field_filters_to_rows_about_the_member(make_org, make_member, monkeypatch):
    monkeypatch.setattr(MembershipRole, "SCOPE_OWN_FIELD", "membership", raising=False)
    org = make_org()
    actor, other = make_member(org), make_member(org)
    grant_row = grant_scope(org, actor, "conversations.view", Scope.OWN)
    own_row = MembershipRole.objects.create(
        organisation=org, membership=actor, role=filler_role(org)
    )
    unrelated = MembershipRole.objects.create(
        organisation=org, membership=other, role=filler_role(org)
    )
    result = apply_scope(
        membership=actor, permission_key="conversations.view", queryset=_rows_queryset(org)
    )
    assert set(result) == {grant_row, own_row}
    assert unrelated not in result


@pytest.mark.django_db
def test_assigned_scope_filters_to_rows_the_member_granted(make_org, make_member, monkeypatch):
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
    result = apply_scope(
        membership=actor, permission_key="conversations.view", queryset=_rows_queryset(org)
    )
    assert granted_by_actor in result
    assert granted_by_other not in result


@pytest.mark.django_db
def test_own_and_assigned_scopes_union(make_org, make_member, monkeypatch):
    monkeypatch.setattr(MembershipRole, "SCOPE_OWN_FIELD", "membership", raising=False)
    monkeypatch.setattr(MembershipRole, "SCOPE_ASSIGNED_FIELD", "granted_by", raising=False)
    org = make_org()
    actor, other, third = make_member(org), make_member(org), make_member(org)
    own_grant = grant_scope(org, actor, "conversations.view", Scope.OWN)
    assigned_grant = grant_scope(org, actor, "conversations.view", Scope.ASSIGNED)
    by_actor = MembershipRole.objects.create(
        organisation=org, membership=other, role=filler_role(org), granted_by=actor
    )
    unrelated = MembershipRole.objects.create(
        organisation=org, membership=third, role=filler_role(org), granted_by=other
    )
    result = apply_scope(
        membership=actor, permission_key="conversations.view", queryset=_rows_queryset(org)
    )
    assert {own_grant, assigned_grant, by_actor} <= set(result)
    assert unrelated not in result


@pytest.mark.django_db
def test_missing_own_field_fails_closed(make_org, make_member):
    org = make_org()
    actor = make_member(org)
    grant_scope(org, actor, "conversations.view", Scope.OWN)
    assert not hasattr(MembershipRole, "SCOPE_OWN_FIELD")
    result = apply_scope(
        membership=actor, permission_key="conversations.view", queryset=_rows_queryset(org)
    )
    assert not result.exists()


@pytest.mark.django_db
def test_missing_assigned_field_fails_closed(make_org, make_member):
    org = make_org()
    actor = make_member(org)
    grant_scope(org, actor, "conversations.view", Scope.ASSIGNED)
    assert not hasattr(MembershipRole, "SCOPE_ASSIGNED_FIELD")
    result = apply_scope(
        membership=actor, permission_key="conversations.view", queryset=_rows_queryset(org)
    )
    assert not result.exists()


@pytest.mark.django_db
def test_result_is_never_wider_than_the_input_queryset(make_org, make_member, monkeypatch):
    monkeypatch.setattr(MembershipRole, "SCOPE_OWN_FIELD", "membership", raising=False)
    org = make_org()
    actor = make_member(org)
    grant_scope(org, actor, "conversations.view", Scope.OWN)
    narrow = _rows_queryset(org).filter(membership=actor)
    result = apply_scope(membership=actor, permission_key="conversations.view", queryset=narrow)
    assert set(result) <= set(narrow)


@pytest.mark.django_db
def test_suspended_membership_gets_nothing_even_with_own_scope(make_org, make_member, monkeypatch):
    monkeypatch.setattr(MembershipRole, "SCOPE_OWN_FIELD", "membership", raising=False)
    org = make_org()
    actor = make_member(org, status="suspended")
    grant_scope(org, actor, "conversations.view", Scope.OWN)
    result = apply_scope(
        membership=actor, permission_key="conversations.view", queryset=_rows_queryset(org)
    )
    assert not result.exists()
