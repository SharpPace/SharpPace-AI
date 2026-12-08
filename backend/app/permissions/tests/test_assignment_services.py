"""Task 3.06 — assignment and group service tests (A7–A9, PW10).

Written before the implementation (CLAUDE.md section 4, step 4). Until
`assign_role`, `revoke_role`, `add_member_to_group` and `assign_group_role` exist
in `permissions.services`, the import below fails with ImportError. That is the
expected red state.

Decisions these tests encode (proposal in Markdown, awaiting project-owner
approval; the owner may change any of them, and the tests change with them):

- A7: `assign_role(*, membership, role, granted_by, actor_is_owner=False)`.
  Refuses cross-organisation role, an archived role, an inactive target, and an
  inactive or foreign `granted_by`. Duplicate active assignment raises
  DomainConflictError. On success it bumps `authorization_version` and writes a
  `role.assigned` audit event.
- PW10 delegation matrix: an owner (`actor_is_owner=True`) may assign any active
  role. Otherwise `granted_by` must hold `roles.assign`, and the role's permission
  keys must be a subset of the grantor's delegable keys. So an administrator may
  assign manager and analyst, but not administrator or owner. A member without
  `roles.assign` is refused even for analyst.
- A8: `revoke_role` keeps history: the row becomes `revoked` and is not deleted.
  It bumps `authorization_version` and writes a `role.revoked` audit event. The
  actor must be in the same organisation and either be an owner or hold
  `roles.assign`.
- A9: `add_member_to_group` and `assign_group_role` enforce same-organisation
  consistency and PW10. They bump `authorization_version` for affected members and
  write audit events. Archived groups and roles are refused.
"""

from datetime import timedelta

import pytest
from django.apps import apps
from django.utils import timezone

from core.exceptions import DomainConflictError, DomainPermissionError, DomainValidationError
from permissions.models import (
    GroupMembership,
    GroupRole,
    MembershipRole,
    TenantGroup,
    TenantRole,
)
from permissions.services import (
    add_member_to_group,
    assign_group_role,
    assign_role,
    revoke_role,
)


def _audit_events(**filters):
    audit_model = apps.get_model("audit", "AuthorizationAuditEvent")
    return audit_model.objects.filter(**filters)


def _version(membership):
    membership_model = apps.get_model("organisations", "OrganisationMembership")
    return membership_model.objects.get(pk=membership.pk).authorization_version


def _administrator(org, make_member, system_roles, owner):
    admin = make_member(org)
    assign_role(
        membership=admin,
        role=system_roles(org)["administrator"],
        granted_by=owner,
        actor_is_owner=True,
    )
    return admin


# --- A7: direct role assignment and the PW10 matrix --------------------------


@pytest.mark.django_db
def test_owner_may_assign_administrator_role(make_org, make_member, system_roles):
    org = make_org()
    roles = system_roles(org)
    owner, target = make_member(org), make_member(org)
    assignment = assign_role(
        membership=target, role=roles["administrator"], granted_by=owner, actor_is_owner=True
    )
    assert assignment.status == MembershipRole.Status.ACTIVE


@pytest.mark.django_db
def test_owner_may_assign_owner_role(make_org, make_member, system_roles):
    org = make_org()
    roles = system_roles(org)
    owner, target = make_member(org), make_member(org)
    assign_role(membership=target, role=roles["owner"], granted_by=owner, actor_is_owner=True)
    assert MembershipRole.objects.filter(membership=target, role=roles["owner"]).exists()


@pytest.mark.django_db
def test_administrator_may_assign_manager_and_analyst(make_org, make_member, system_roles):
    org = make_org()
    roles = system_roles(org)
    owner = make_member(org)
    admin = _administrator(org, make_member, system_roles, owner)
    manager_target, analyst_target = make_member(org), make_member(org)
    assign_role(membership=manager_target, role=roles["manager"], granted_by=admin)
    assign_role(membership=analyst_target, role=roles["analyst"], granted_by=admin)
    assert MembershipRole.objects.filter(membership=manager_target).exists()
    assert MembershipRole.objects.filter(membership=analyst_target).exists()


@pytest.mark.django_db
def test_administrator_cannot_assign_administrator_role(make_org, make_member, system_roles):
    org = make_org()
    roles = system_roles(org)
    owner = make_member(org)
    admin = _administrator(org, make_member, system_roles, owner)
    target = make_member(org)
    with pytest.raises(DomainPermissionError):
        assign_role(membership=target, role=roles["administrator"], granted_by=admin)
    assert not MembershipRole.objects.filter(membership=target).exists()


@pytest.mark.django_db
def test_administrator_cannot_assign_owner_role(make_org, make_member, system_roles):
    org = make_org()
    roles = system_roles(org)
    owner = make_member(org)
    admin = _administrator(org, make_member, system_roles, owner)
    target = make_member(org)
    with pytest.raises(DomainPermissionError):
        assign_role(membership=target, role=roles["owner"], granted_by=admin)
    assert not MembershipRole.objects.filter(membership=target).exists()


@pytest.mark.django_db
def test_member_without_roles_assign_is_refused_even_for_analyst(
    make_org, make_member, system_roles
):
    org = make_org()
    roles = system_roles(org)
    owner = make_member(org)
    support = make_member(org)
    assign_role(
        membership=support, role=roles["support_agent"], granted_by=owner, actor_is_owner=True
    )
    target = make_member(org)
    with pytest.raises(DomainPermissionError):
        assign_role(membership=target, role=roles["analyst"], granted_by=support)


@pytest.mark.django_db
def test_suspended_granter_is_refused_even_as_owner(make_org, make_member, system_roles):
    org = make_org()
    roles = system_roles(org)
    suspended_owner = make_member(org, status="suspended")
    target = make_member(org)
    with pytest.raises(DomainPermissionError):
        assign_role(
            membership=target,
            role=roles["analyst"],
            granted_by=suspended_owner,
            actor_is_owner=True,
        )


@pytest.mark.django_db
def test_granter_from_another_organisation_is_refused(make_org, make_member, system_roles):
    acme = make_org("Acme Retail", "acme-retail")
    globex = make_org("Globex", "globex")
    acme_roles = system_roles(acme)
    globex_owner = make_member(globex)
    target = make_member(acme)
    with pytest.raises(DomainPermissionError):
        assign_role(
            membership=target,
            role=acme_roles["analyst"],
            granted_by=globex_owner,
            actor_is_owner=True,
        )


@pytest.mark.django_db
def test_archived_role_cannot_be_assigned(make_org, make_member, system_roles):
    org = make_org()
    role = system_roles(org)["analyst"]
    role.status = TenantRole.Status.ARCHIVED
    owner, target = make_member(org), make_member(org)
    with pytest.raises(DomainValidationError):
        assign_role(membership=target, role=role, granted_by=owner, actor_is_owner=True)


@pytest.mark.django_db
def test_suspended_target_membership_cannot_receive_a_role(make_org, make_member, system_roles):
    org = make_org()
    roles = system_roles(org)
    owner = make_member(org)
    target = make_member(org, status="suspended")
    with pytest.raises(DomainValidationError):
        assign_role(membership=target, role=roles["analyst"], granted_by=owner, actor_is_owner=True)


@pytest.mark.django_db
def test_role_from_another_organisation_is_refused(make_org, make_member, system_roles):
    acme = make_org("Acme Retail", "acme-retail")
    globex = make_org("Globex", "globex")
    globex_role = system_roles(globex)["analyst"]
    owner, target = make_member(acme), make_member(acme)
    with pytest.raises(DomainValidationError):
        assign_role(membership=target, role=globex_role, granted_by=owner, actor_is_owner=True)


@pytest.mark.django_db
def test_duplicate_active_assignment_raises_conflict(make_org, make_member, system_roles):
    org = make_org()
    roles = system_roles(org)
    owner, target = make_member(org), make_member(org)
    assign_role(membership=target, role=roles["analyst"], granted_by=owner, actor_is_owner=True)
    with pytest.raises(DomainConflictError):
        assign_role(membership=target, role=roles["analyst"], granted_by=owner, actor_is_owner=True)


@pytest.mark.django_db
def test_reassignment_after_revoke_is_allowed(make_org, make_member, system_roles):
    org = make_org()
    roles = system_roles(org)
    owner, target = make_member(org), make_member(org)
    assign_role(membership=target, role=roles["analyst"], granted_by=owner, actor_is_owner=True)
    revoke_role(membership=target, role=roles["analyst"], actor=owner, actor_is_owner=True)
    assign_role(membership=target, role=roles["analyst"], granted_by=owner, actor_is_owner=True)
    assert MembershipRole.objects.filter(membership=target).count() == 2
    assert (
        MembershipRole.objects.filter(
            membership=target, status=MembershipRole.Status.ACTIVE
        ).count()
        == 1
    )


@pytest.mark.django_db
def test_assignment_bumps_authorization_version(make_org, make_member, system_roles):
    org = make_org()
    roles = system_roles(org)
    owner, target = make_member(org), make_member(org)
    before = _version(target)
    assign_role(membership=target, role=roles["analyst"], granted_by=owner, actor_is_owner=True)
    assert _version(target) == before + 1


@pytest.mark.django_db
def test_assignment_writes_role_assigned_audit_event(make_org, make_member, system_roles):
    org = make_org()
    roles = system_roles(org)
    owner, target = make_member(org), make_member(org)
    assign_role(membership=target, role=roles["analyst"], granted_by=owner, actor_is_owner=True)
    event = _audit_events(event_type="role.assigned").get()
    assert event.organisation_id == org.pk
    assert event.actor_membership_id == owner.pk
    assert event.target_type == "membership"
    assert event.target_ref == str(target.public_id)
    assert event.context == {"role_key": "analyst"}


# --- A8: revocation -----------------------------------------------------------


@pytest.mark.django_db
def test_revoke_keeps_history_and_marks_row_revoked(make_org, make_member, system_roles):
    org = make_org()
    roles = system_roles(org)
    owner, target = make_member(org), make_member(org)
    assign_role(membership=target, role=roles["analyst"], granted_by=owner, actor_is_owner=True)
    revoke_role(membership=target, role=roles["analyst"], actor=owner, actor_is_owner=True)
    rows = MembershipRole.objects.filter(membership=target)
    assert rows.count() == 1
    assert rows.get().status == MembershipRole.Status.REVOKED


@pytest.mark.django_db
def test_revoke_sets_updated_at_and_bumps_version(make_org, make_member, system_roles):
    org = make_org()
    roles = system_roles(org)
    owner, target = make_member(org), make_member(org)
    assign_role(membership=target, role=roles["analyst"], granted_by=owner, actor_is_owner=True)
    before = _version(target)
    moment = timezone.now() + timedelta(days=1)
    revoke_role(
        membership=target, role=roles["analyst"], actor=owner, actor_is_owner=True, now=moment
    )
    assert MembershipRole.objects.get(membership=target).updated_at == moment
    assert _version(target) == before + 1


@pytest.mark.django_db
def test_revoke_writes_role_revoked_audit_event(make_org, make_member, system_roles):
    org = make_org()
    roles = system_roles(org)
    owner, target = make_member(org), make_member(org)
    assign_role(membership=target, role=roles["analyst"], granted_by=owner, actor_is_owner=True)
    revoke_role(membership=target, role=roles["analyst"], actor=owner, actor_is_owner=True)
    assert _audit_events(event_type="role.revoked").count() == 1


@pytest.mark.django_db
def test_revoke_requires_roles_assign_for_non_owner(make_org, make_member, system_roles):
    org = make_org()
    roles = system_roles(org)
    owner, target = make_member(org), make_member(org)
    assign_role(membership=target, role=roles["analyst"], granted_by=owner, actor_is_owner=True)
    support = make_member(org)
    assign_role(
        membership=support, role=roles["support_agent"], granted_by=owner, actor_is_owner=True
    )
    with pytest.raises(DomainPermissionError):
        revoke_role(membership=target, role=roles["analyst"], actor=support)
    assert MembershipRole.objects.get(membership=target).status == MembershipRole.Status.ACTIVE


@pytest.mark.django_db
def test_revoking_an_unassigned_role_raises_conflict(make_org, make_member, system_roles):
    org = make_org()
    roles = system_roles(org)
    owner, target = make_member(org), make_member(org)
    with pytest.raises(DomainConflictError):
        revoke_role(membership=target, role=roles["analyst"], actor=owner, actor_is_owner=True)


@pytest.mark.django_db
def test_revoke_by_actor_from_another_organisation_is_refused(make_org, make_member, system_roles):
    acme = make_org("Acme Retail", "acme-retail")
    globex = make_org("Globex", "globex")
    acme_roles = system_roles(acme)
    owner, target = make_member(acme), make_member(acme)
    assign_role(
        membership=target, role=acme_roles["analyst"], granted_by=owner, actor_is_owner=True
    )
    globex_owner = make_member(globex)
    with pytest.raises(DomainPermissionError):
        revoke_role(
            membership=target,
            role=acme_roles["analyst"],
            actor=globex_owner,
            actor_is_owner=True,
        )


# --- A9: group services -------------------------------------------------------


@pytest.mark.django_db
def test_add_member_to_group_links_bumps_version_and_audits(make_org, make_member):
    org = make_org()
    owner, member = make_member(org), make_member(org)
    group = TenantGroup.objects.create(organisation=org, name="Ops")
    before = _version(member)
    link = add_member_to_group(group=group, membership=member, actor=owner)
    assert isinstance(link, GroupMembership)
    assert _version(member) == before + 1
    assert _audit_events(event_type="group.member_added").count() == 1


@pytest.mark.django_db
def test_add_member_rejects_group_from_another_organisation(make_org, make_member):
    acme = make_org("Acme Retail", "acme-retail")
    globex = make_org("Globex", "globex")
    owner, member = make_member(acme), make_member(acme)
    group = TenantGroup.objects.create(organisation=globex, name="Ops")
    with pytest.raises(DomainValidationError):
        add_member_to_group(group=group, membership=member, actor=owner)


@pytest.mark.django_db
def test_add_member_rejects_archived_group(make_org, make_member):
    org = make_org()
    owner, member = make_member(org), make_member(org)
    group = TenantGroup.objects.create(
        organisation=org, name="Ops", status=TenantGroup.Status.ARCHIVED
    )
    with pytest.raises(DomainValidationError):
        add_member_to_group(group=group, membership=member, actor=owner)


@pytest.mark.django_db
def test_add_member_rejects_suspended_membership(make_org, make_member):
    org = make_org()
    owner = make_member(org)
    member = make_member(org, status="suspended")
    group = TenantGroup.objects.create(organisation=org, name="Ops")
    with pytest.raises(DomainValidationError):
        add_member_to_group(group=group, membership=member, actor=owner)


@pytest.mark.django_db
def test_add_member_rejects_actor_from_another_organisation(make_org, make_member):
    acme = make_org("Acme Retail", "acme-retail")
    globex = make_org("Globex", "globex")
    member = make_member(acme)
    group = TenantGroup.objects.create(organisation=acme, name="Ops")
    globex_owner = make_member(globex)
    with pytest.raises(DomainPermissionError):
        add_member_to_group(group=group, membership=member, actor=globex_owner)


@pytest.mark.django_db
def test_same_member_cannot_be_added_to_a_group_twice(make_org, make_member):
    org = make_org()
    owner, member = make_member(org), make_member(org)
    group = TenantGroup.objects.create(organisation=org, name="Ops")
    add_member_to_group(group=group, membership=member, actor=owner)
    with pytest.raises(DomainConflictError):
        add_member_to_group(group=group, membership=member, actor=owner)


@pytest.mark.django_db
def test_administrator_may_assign_manager_role_to_group(make_org, make_member, system_roles):
    org = make_org()
    roles = system_roles(org)
    owner = make_member(org)
    admin = _administrator(org, make_member, system_roles, owner)
    group = TenantGroup.objects.create(organisation=org, name="Ops")
    assignment = assign_group_role(group=group, role=roles["manager"], granted_by=admin)
    assert isinstance(assignment, GroupRole)


@pytest.mark.django_db
def test_administrator_cannot_assign_administrator_role_to_group(
    make_org, make_member, system_roles
):
    org = make_org()
    roles = system_roles(org)
    owner = make_member(org)
    admin = _administrator(org, make_member, system_roles, owner)
    group = TenantGroup.objects.create(organisation=org, name="Ops")
    with pytest.raises(DomainPermissionError):
        assign_group_role(group=group, role=roles["administrator"], granted_by=admin)
    assert not GroupRole.objects.filter(group=group).exists()


@pytest.mark.django_db
def test_group_role_assignment_bumps_every_member_version(make_org, make_member, system_roles):
    org = make_org()
    roles = system_roles(org)
    owner = make_member(org)
    group = TenantGroup.objects.create(organisation=org, name="Ops")
    first, second = make_member(org), make_member(org)
    outsider = make_member(org)
    for member in (first, second):
        add_member_to_group(group=group, membership=member, actor=owner)
    before = {m.pk: _version(m) for m in (first, second, outsider)}
    assign_group_role(group=group, role=roles["analyst"], granted_by=owner, actor_is_owner=True)
    assert _version(first) == before[first.pk] + 1
    assert _version(second) == before[second.pk] + 1
    assert _version(outsider) == before[outsider.pk]


@pytest.mark.django_db
def test_group_role_rejects_archived_group(make_org, make_member, system_roles):
    org = make_org()
    roles = system_roles(org)
    owner = make_member(org)
    group = TenantGroup.objects.create(
        organisation=org, name="Ops", status=TenantGroup.Status.ARCHIVED
    )
    with pytest.raises(DomainValidationError):
        assign_group_role(group=group, role=roles["analyst"], granted_by=owner, actor_is_owner=True)


@pytest.mark.django_db
def test_group_role_rejects_role_from_another_organisation(make_org, make_member, system_roles):
    acme = make_org("Acme Retail", "acme-retail")
    globex = make_org("Globex", "globex")
    owner = make_member(acme)
    group = TenantGroup.objects.create(organisation=acme, name="Ops")
    with pytest.raises(DomainValidationError):
        assign_group_role(
            group=group,
            role=system_roles(globex)["analyst"],
            granted_by=owner,
            actor_is_owner=True,
        )


@pytest.mark.django_db
def test_group_role_assignment_writes_audit_event(make_org, make_member, system_roles):
    org = make_org()
    roles = system_roles(org)
    owner = make_member(org)
    group = TenantGroup.objects.create(organisation=org, name="Ops")
    assign_group_role(group=group, role=roles["analyst"], granted_by=owner, actor_is_owner=True)
    event = _audit_events(event_type="group.role_assigned").get()
    assert event.target_type == "group"
    assert event.target_ref == str(group.public_id)
    assert event.context == {"role_key": "analyst"}
