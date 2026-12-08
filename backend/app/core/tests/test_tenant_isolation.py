"""Task 3.13 — tenant isolation integration tests.

Written before the implementation of the integration points (CLAUDE.md section 4,
step 4). These tests run against the guards built in Tasks 3.01–3.12 and prove that
they compose. Until every guard they touch exists, the imports below fail. That is
the expected red state.

Placement: this suite lives in `core/tests/`. Composing `organisations`, `permissions`
and `core` in one place is what `core` is for. The structure rule scans domain apps
only, so this file may import from all of them.

Argument conventions (taken from the owner-incorporated services):
- `organisations.services` takes the acting **user** as `actor`.
- `permissions.services` takes the acting **membership** as `actor` (revoke_role,
  add_member_to_group) or as `granted_by` (assign_role, assign_group_role).

Decisions these tests encode (proposal awaiting project-owner approval; the owner may
change any of them, and the tests change with them):

- Tenant resolution composes with the permission classes. A request that resolves to
  no organisation or membership is denied by `IsActiveMember` and by the engine.
- `get_tenant_object_or_404` returns the same error for a foreign-tenant id and for a
  missing id. It is never 403. Nothing leaks about which ids exist.
- Revoking a membership, a role, a group or a permission takes effect at once. There
  is no waiting for a cache to expire.
- A cross-organisation role, group or ownership link is refused at the service layer.
- `own` and `assigned` scopes apply to lists and to single objects, and a list never
  widens beyond the caller's tenant queryset.
- A superuser with no membership gets no tenant permission at the request level.
"""

import pytest
from django.contrib.auth import get_user_model
from django.test import RequestFactory

from core.authorization import (
    filter_queryset_by_scope,
    get_capability_document,
    has_tenant_permission,
)
from core.exceptions import (
    DomainConflictError,
    DomainNotFoundError,
    DomainPermissionError,
    DomainValidationError,
)
from core.permissions import IsActiveMember, require_permission
from core.tenancy import get_tenant_object_or_404
from organisations.middleware import TenantResolutionMiddleware
from organisations.models import OrganisationMembership
from organisations.services import grant_ownership, revoke_membership
from organisations.tests.helpers import grant_permission, make_member, make_org
from permissions.models import MembershipRole, PermissionDefinition, TenantGroup, TenantRole
from permissions.scopes import Scope
from permissions.services import (
    add_member_to_group,
    assign_group_role,
    assign_role,
    instantiate_system_roles,
    revoke_role,
)
from permissions.tests.helpers import grant_scope


def _resolve(user, header=None, session=None):
    extra = {"HTTP_X_ORGANISATION_ID": header} if header is not None else {}
    request = RequestFactory().get("/", **extra)
    request.user = user
    request.session = session if session is not None else {}
    return TenantResolutionMiddleware(lambda req: req)(request)


def _fresh(membership):
    return OrganisationMembership.objects.get(pk=membership.pk)


def _owner(organisation, email):
    membership = make_member(organisation, email)
    grant_ownership(organisation=organisation, membership=membership)
    return membership


def _analyst_role(organisation):
    return next(
        role for role in instantiate_system_roles(organisation) if role.role_key == "analyst"
    )


def _can_view_members(membership):
    return has_tenant_permission(membership=membership, permission_key="members.view")


def _can_view_analytics(membership):
    return has_tenant_permission(membership=membership, permission_key="analytics.view")


# --- A. Tenant resolution composed with permission checks ---------------------


@pytest.mark.django_db
def test_cross_tenant_header_resolves_nothing_and_is_denied():
    acme, globex = make_org("Acme Retail", "acme-retail"), make_org("Globex", "globex")
    member = make_member(acme, "member@example.com")
    grant_scope(acme, member, "members.view", Scope.TENANT)
    resolved = _resolve(member.user, header=str(globex.public_id))
    assert resolved.membership is None
    assert IsActiveMember().has_permission(resolved, None) is False


@pytest.mark.django_db
@pytest.mark.parametrize("org_status", ["suspended", "closed"])
def test_inactive_organisation_is_denied_through_resolution(org_status):
    org = make_org(status=org_status)
    member = make_member(org, "member@example.com")
    grant_scope(org, member, "members.view", Scope.TENANT)
    resolved = _resolve(member.user, header=str(org.public_id))
    assert resolved.membership is None
    assert IsActiveMember().has_permission(resolved, None) is False


@pytest.mark.django_db
@pytest.mark.parametrize("membership_status", ["suspended", "revoked"])
def test_inactive_membership_is_denied_through_resolution(membership_status):
    org = make_org()
    member = make_member(org, "member@example.com", status=membership_status)
    grant_scope(org, member, "members.view", Scope.TENANT)
    resolved = _resolve(member.user, header=str(org.public_id))
    assert resolved.membership is None
    assert IsActiveMember().has_permission(resolved, None) is False


@pytest.mark.django_db
def test_malformed_header_is_denied_even_when_the_session_names_a_valid_organisation():
    org = make_org()
    member = make_member(org, "member@example.com")
    grant_scope(org, member, "members.view", Scope.TENANT)
    resolved = _resolve(member.user, header="garbage", session={"active_organisation_id": org.pk})
    assert resolved.membership is None
    assert IsActiveMember().has_permission(resolved, None) is False


@pytest.mark.django_db
def test_session_naming_a_foreign_organisation_is_denied():
    acme, globex = make_org("Acme Retail", "acme-retail"), make_org("Globex", "globex")
    member = make_member(acme, "member@example.com")
    grant_scope(acme, member, "members.view", Scope.TENANT)
    resolved = _resolve(member.user, session={"active_organisation_id": globex.pk})
    assert resolved.membership is None


# --- B. 404, not 403 -----------------------------------------------------------


@pytest.mark.django_db
def test_foreign_tenant_object_is_not_found_not_forbidden():
    acme, globex = make_org("Acme Retail", "acme-retail"), make_org("Globex", "globex")
    foreign_role = TenantRole.objects.create(
        organisation=globex, name="Analyst", role_key="analyst"
    )
    with pytest.raises(DomainNotFoundError) as foreign:
        get_tenant_object_or_404(TenantRole.objects.all(), acme, pk=foreign_role.pk)
    assert not isinstance(foreign.value, DomainPermissionError)


@pytest.mark.django_db
def test_foreign_and_missing_objects_raise_indistinguishable_errors():
    acme, globex = make_org("Acme Retail", "acme-retail"), make_org("Globex", "globex")
    foreign_role = TenantRole.objects.create(
        organisation=globex, name="Analyst", role_key="analyst"
    )
    with pytest.raises(DomainNotFoundError) as foreign:
        get_tenant_object_or_404(TenantRole.objects.all(), acme, pk=foreign_role.pk)
    with pytest.raises(DomainNotFoundError) as missing:
        get_tenant_object_or_404(TenantRole.objects.all(), acme, pk=999_999)
    assert type(foreign.value) is type(missing.value)
    assert str(foreign.value) == str(missing.value)


# --- C. Last-owner protection and immediate access loss -------------------------


@pytest.mark.django_db
def test_last_owner_cannot_remove_themselves_and_keeps_access():
    org = make_org()
    owner = _owner(org, "owner@example.com")
    grant_permission(org, owner, "members.view")
    grant_permission(org, owner, "members.remove")
    with pytest.raises(DomainConflictError):
        revoke_membership(organisation=org, membership=owner, actor=owner.user)
    assert _can_view_members(_fresh(owner)) is True


@pytest.mark.django_db
def test_revoked_membership_loses_access_immediately_and_cannot_resolve():
    org = make_org()
    owner = _owner(org, "owner@example.com")
    grant_permission(org, owner, "members.remove")
    target = _owner(org, "second@example.com")
    grant_scope(org, target, "members.view", Scope.TENANT)
    assert _can_view_members(_fresh(target)) is True

    revoke_membership(organisation=org, membership=target, actor=owner.user)

    assert _can_view_members(_fresh(target)) is False
    assert _resolve(target.user, header=str(org.public_id)).membership is None


@pytest.mark.django_db
def test_revoking_a_membership_bumps_its_authorization_version():
    org = make_org()
    owner = _owner(org, "owner@example.com")
    grant_permission(org, owner, "members.remove")
    target = make_member(org, "target@example.com")
    before = _fresh(target).authorization_version
    revoke_membership(organisation=org, membership=target, actor=owner.user)
    assert _fresh(target).authorization_version == before + 1


# --- D. Cross-organisation links are refused ------------------------------------


@pytest.mark.django_db
def test_role_from_another_organisation_cannot_be_assigned():
    acme, globex = make_org("Acme Retail", "acme-retail"), make_org("Globex", "globex")
    owner = _owner(acme, "owner@example.com")
    foreign_role = TenantRole.objects.create(
        organisation=globex, name="Analyst", role_key="analyst"
    )
    with pytest.raises(DomainValidationError):
        assign_role(
            membership=make_member(acme, "target@example.com"),
            role=foreign_role,
            granted_by=owner,
            actor_is_owner=True,
        )


@pytest.mark.django_db
def test_role_from_another_organisation_cannot_be_granted_to_a_group():
    acme, globex = make_org("Acme Retail", "acme-retail"), make_org("Globex", "globex")
    owner = _owner(acme, "owner@example.com")
    group = TenantGroup.objects.create(organisation=acme, name="Ops")
    foreign_role = TenantRole.objects.create(
        organisation=globex, name="Analyst", role_key="analyst"
    )
    with pytest.raises(DomainValidationError):
        assign_group_role(group=group, role=foreign_role, granted_by=owner, actor_is_owner=True)


@pytest.mark.django_db
def test_membership_from_another_organisation_cannot_join_a_group():
    acme, globex = make_org("Acme Retail", "acme-retail"), make_org("Globex", "globex")
    owner = _owner(acme, "owner@example.com")
    group = TenantGroup.objects.create(organisation=acme, name="Ops")
    with pytest.raises(DomainValidationError):
        add_member_to_group(
            group=group, membership=make_member(globex, "foreign@example.com"), actor=owner
        )


@pytest.mark.django_db
def test_membership_from_another_organisation_cannot_be_granted_ownership():
    acme, globex = make_org("Acme Retail", "acme-retail"), make_org("Globex", "globex")
    with pytest.raises(DomainValidationError):
        grant_ownership(organisation=acme, membership=make_member(globex, "foreign@example.com"))


# --- E. Custom roles with own and assigned scopes --------------------------------


@pytest.mark.django_db
def test_own_scope_list_returns_only_the_callers_own_membership_row():
    org = make_org()
    actor, other = make_member(org, "actor@example.com"), make_member(org, "other@example.com")
    grant_scope(org, actor, "members.view", Scope.OWN)
    queryset = OrganisationMembership.objects.filter(organisation=org)
    result = filter_queryset_by_scope(
        membership=actor, permission_key="members.view", queryset=queryset
    )
    assert set(result) == {actor}
    assert other not in result


@pytest.mark.django_db
def test_own_scope_object_check_matches_only_the_callers_membership():
    org = make_org()
    actor, other = make_member(org, "actor@example.com"), make_member(org, "other@example.com")
    grant_scope(org, actor, "members.view", Scope.OWN)
    assert has_tenant_permission(membership=actor, permission_key="members.view", obj=actor) is True
    assert (
        has_tenant_permission(membership=actor, permission_key="members.view", obj=other) is False
    )


@pytest.mark.django_db
def test_assigned_scope_list_returns_only_rows_granted_by_the_caller(monkeypatch):
    monkeypatch.setattr(MembershipRole, "SCOPE_ASSIGNED_FIELD", "granted_by", raising=False)
    org = make_org()
    actor = make_member(org, "actor@example.com")
    other = make_member(org, "other@example.com")
    grant_scope(org, actor, "conversations.view", Scope.ASSIGNED)
    mine = grant_scope(
        org,
        make_member(org, "mine@example.com"),
        "conversations.view",
        Scope.TENANT,
        granted_by=actor,
    )
    theirs = grant_scope(
        org,
        make_member(org, "theirs@example.com"),
        "conversations.view",
        Scope.TENANT,
        granted_by=other,
    )
    queryset = MembershipRole.objects.filter(organisation=org)
    result = filter_queryset_by_scope(
        membership=actor, permission_key="conversations.view", queryset=queryset
    )
    assert set(result) == {mine}
    assert theirs not in result


@pytest.mark.django_db
def test_assigned_scope_object_check_matches_only_rows_granted_by_the_caller(monkeypatch):
    monkeypatch.setattr(MembershipRole, "SCOPE_ASSIGNED_FIELD", "granted_by", raising=False)
    org = make_org()
    actor = make_member(org, "actor@example.com")
    other = make_member(org, "other@example.com")
    grant_scope(org, actor, "conversations.view", Scope.ASSIGNED)
    mine = grant_scope(
        org,
        make_member(org, "mine@example.com"),
        "conversations.view",
        Scope.TENANT,
        granted_by=actor,
    )
    theirs = grant_scope(
        org,
        make_member(org, "theirs@example.com"),
        "conversations.view",
        Scope.TENANT,
        granted_by=other,
    )
    assert has_tenant_permission(membership=actor, permission_key="conversations.view", obj=mine)
    assert not has_tenant_permission(
        membership=actor, permission_key="conversations.view", obj=theirs
    )


@pytest.mark.django_db
def test_tenant_scope_list_never_widens_beyond_the_callers_queryset():
    acme, globex = make_org("Acme Retail", "acme-retail"), make_org("Globex", "globex")
    actor = make_member(acme, "actor@example.com")
    grant_scope(acme, actor, "conversations.view", Scope.TENANT)
    foreign = grant_scope(
        globex, make_member(globex, "foreign@example.com"), "conversations.view", Scope.TENANT
    )
    acme_rows = MembershipRole.objects.filter(organisation=acme)
    result = filter_queryset_by_scope(
        membership=actor, permission_key="conversations.view", queryset=acme_rows
    )
    assert foreign not in result
    assert set(result) == set(acme_rows)


# --- F. Superusers without membership -------------------------------------------


@pytest.mark.django_db
def test_superuser_without_membership_is_denied_tenant_permissions():
    superuser = get_user_model().objects.create_user(
        email="root@example.com",
        password="Correct-Horse-9-battery",  # noqa: S106 - test fixture
    )
    superuser.is_staff = True
    superuser.is_superuser = True
    superuser.save()
    resolved = _resolve(superuser, header=str(make_org().public_id))
    assert resolved.membership is None
    permission = require_permission("members.view")()
    assert permission.has_permission(resolved, None) is False


# --- G. Immediate loss on revoke_role, archived group, inactive permission, archived role


@pytest.mark.django_db
def test_revoked_role_is_lost_immediately_and_drops_from_the_capability_document():
    org = make_org()
    owner = _owner(org, "owner@example.com")
    member = make_member(org, "member@example.com")
    analyst = _analyst_role(org)
    assign_role(membership=member, role=analyst, granted_by=owner, actor_is_owner=True)
    assert _can_view_analytics(_fresh(member)) is True

    revoke_role(membership=member, role=analyst, actor=owner, actor_is_owner=True)

    assert _can_view_analytics(_fresh(member)) is False
    assert "analytics.view" not in get_capability_document(_fresh(member))["permissions"]


@pytest.mark.django_db
def test_archived_group_removes_its_role_from_members_at_once():
    org = make_org()
    owner = _owner(org, "owner@example.com")
    member = make_member(org, "member@example.com")
    group = TenantGroup.objects.create(organisation=org, name="Ops")
    add_member_to_group(group=group, membership=member, actor=owner)
    assign_group_role(group=group, role=_analyst_role(org), granted_by=owner, actor_is_owner=True)
    assert _can_view_analytics(_fresh(member)) is True

    TenantGroup.objects.filter(pk=group.pk).update(status=TenantGroup.Status.ARCHIVED)

    assert _can_view_analytics(_fresh(member)) is False


@pytest.mark.django_db
def test_inactive_permission_definition_removes_the_permission_at_once():
    org = make_org()
    owner = _owner(org, "owner@example.com")
    member = make_member(org, "member@example.com")
    assign_role(membership=member, role=_analyst_role(org), granted_by=owner, actor_is_owner=True)
    assert _can_view_analytics(_fresh(member)) is True

    PermissionDefinition.objects.filter(permission_key="analytics.view").update(is_active=False)

    assert _can_view_analytics(_fresh(member)) is False


@pytest.mark.django_db
def test_archived_role_removes_the_permission_at_once():
    org = make_org()
    owner = _owner(org, "owner@example.com")
    member = make_member(org, "member@example.com")
    analyst = _analyst_role(org)
    assign_role(membership=member, role=analyst, granted_by=owner, actor_is_owner=True)
    assert _can_view_analytics(_fresh(member)) is True

    TenantRole.objects.filter(pk=analyst.pk).update(status=TenantRole.Status.ARCHIVED)

    assert _can_view_analytics(_fresh(member)) is False
