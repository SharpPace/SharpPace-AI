"""Task 3.06 — assignment and group model tests (A1–A5).

Written before the implementation (CLAUDE.md section 4, step 4). Until
`MembershipRole`, `TenantGroup`, `GroupMembership` and `GroupRole` exist in
`permissions.models`, the import below fails with ImportError. That is the
expected red state.

Decisions these tests encode (proposal in Markdown, awaiting project-owner
approval; the owner may change any of them, and the tests change with them):

- A1: `MembershipRole` (direct role assignment) has `organisation`, `membership`
  (CASCADE, related "role_assignments"), `role` (CASCADE, related
  "membership_assignments"), `granted_by` (nullable, SET_NULL, related
  "membership_roles_granted"), and `status` active/revoked with a CHECK.
  Revocation keeps history: revoked rows stay in the table.
- A2: a partial unique constraint allows one ACTIVE assignment per
  (organisation, membership, role). Revoked duplicates are allowed.
- A3: `TenantGroup` has a case-insensitive partial unique active name per
  organisation. Archived names can be reused. `status` active/archived with a CHECK.
- A4: `GroupMembership` is unique on (organisation, group, membership).
- A5: `GroupRole` mirrors `MembershipRole` for groups (partial unique on active
  rows, status CHECK). `clean()` on every link model rejects cross-organisation
  foreign keys.
"""

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models.deletion import CASCADE, SET_NULL

from core.models import BaseModel
from permissions.models import (
    GroupMembership,
    GroupRole,
    MembershipRole,
    TenantGroup,
    TenantRole,
)


def _role(org, role_key="analyst"):
    return TenantRole.objects.create(organisation=org, name=role_key.title(), role_key=role_key)


def _group(org, name="Ops", **overrides):
    return TenantGroup.objects.create(organisation=org, name=name, **overrides)


# --- Structure (declared rules) ---------------------------------------------


@pytest.mark.unit
def test_all_assignment_models_inherit_base_model():
    for model in (MembershipRole, TenantGroup, GroupMembership, GroupRole):
        assert issubclass(model, BaseModel), model.__name__


@pytest.mark.unit
def test_membership_role_foreign_key_rules():
    membership = MembershipRole._meta.get_field("membership")
    role = MembershipRole._meta.get_field("role")
    granted_by = MembershipRole._meta.get_field("granted_by")
    assert membership.remote_field.on_delete is CASCADE
    assert membership.remote_field.related_name == "role_assignments"
    assert role.remote_field.on_delete is CASCADE
    assert role.remote_field.related_name == "membership_assignments"
    assert granted_by.remote_field.on_delete is SET_NULL
    assert granted_by.null is True
    assert granted_by.remote_field.related_name == "membership_roles_granted"


@pytest.mark.unit
def test_membership_role_declared_constraints_and_index():
    names = {constraint.name for constraint in MembershipRole._meta.constraints}
    assert {"membership_role_active_unique", "membership_role_status_valid"} <= names
    assert "membership_role_org_mem_idx" in {i.name for i in MembershipRole._meta.indexes}


@pytest.mark.unit
def test_membership_role_status_choices_are_active_and_revoked():
    assert set(MembershipRole.Status.values) == {"active", "revoked"}


@pytest.mark.unit
def test_tenant_group_foreign_key_and_constraints():
    organisation = TenantGroup._meta.get_field("organisation")
    assert organisation.remote_field.on_delete is CASCADE
    assert organisation.remote_field.related_name == "groups"
    assert TenantGroup._meta.ordering == ["name"]
    names = {constraint.name for constraint in TenantGroup._meta.constraints}
    assert {"tenant_group_active_name_unique", "tenant_group_status_valid"} <= names


@pytest.mark.unit
def test_group_membership_foreign_key_rules_and_uniqueness_name():
    group = GroupMembership._meta.get_field("group")
    membership = GroupMembership._meta.get_field("membership")
    assert group.remote_field.on_delete is CASCADE
    assert group.remote_field.related_name == "memberships"
    assert membership.remote_field.on_delete is CASCADE
    assert membership.remote_field.related_name == "group_memberships"
    names = {constraint.name for constraint in GroupMembership._meta.constraints}
    assert "group_membership_unique" in names


@pytest.mark.unit
def test_group_role_foreign_key_rules_and_constraints():
    group = GroupRole._meta.get_field("group")
    role = GroupRole._meta.get_field("role")
    granted_by = GroupRole._meta.get_field("granted_by")
    assert group.remote_field.related_name == "role_assignments"
    assert role.remote_field.related_name == "group_assignments"
    assert granted_by.remote_field.on_delete is SET_NULL
    names = {constraint.name for constraint in GroupRole._meta.constraints}
    assert {"group_role_active_unique", "group_role_status_valid"} <= names


# --- MembershipRole (A1, A2, A5 cross-org) ----------------------------------


@pytest.mark.django_db
def test_membership_role_defaults_to_active(make_org, make_member):
    org = make_org()
    assignment = MembershipRole.objects.create(
        organisation=org, membership=make_member(org), role=_role(org)
    )
    assert assignment.status == MembershipRole.Status.ACTIVE


@pytest.mark.django_db
def test_second_active_assignment_of_same_role_is_rejected(make_org, make_member):
    org = make_org()
    member = make_member(org)
    role = _role(org)
    MembershipRole.objects.create(organisation=org, membership=member, role=role)
    with pytest.raises(IntegrityError), transaction.atomic():
        MembershipRole.objects.create(organisation=org, membership=member, role=role)


@pytest.mark.django_db
def test_revoked_duplicates_are_allowed_by_partial_unique(make_org, make_member):
    org = make_org()
    member = make_member(org)
    role = _role(org)
    MembershipRole.objects.create(
        organisation=org, membership=member, role=role, status=MembershipRole.Status.REVOKED
    )
    MembershipRole.objects.create(
        organisation=org, membership=member, role=role, status=MembershipRole.Status.REVOKED
    )
    MembershipRole.objects.create(organisation=org, membership=member, role=role)
    assert MembershipRole.objects.filter(membership=member).count() == 3


@pytest.mark.django_db
def test_membership_role_status_check_rejects_unknown_value(make_org, make_member):
    org = make_org()
    with pytest.raises(IntegrityError), transaction.atomic():
        MembershipRole.objects.create(
            organisation=org, membership=make_member(org), role=_role(org), status="suspended"
        )


@pytest.mark.django_db
def test_membership_role_clean_rejects_membership_from_another_organisation(make_org, make_member):
    acme = make_org("Acme Retail", "acme-retail")
    globex = make_org("Globex", "globex")
    assignment = MembershipRole(organisation=acme, membership=make_member(globex), role=_role(acme))
    with pytest.raises(ValidationError):
        assignment.clean()


@pytest.mark.django_db
def test_membership_role_clean_rejects_role_from_another_organisation(make_org, make_member):
    acme = make_org("Acme Retail", "acme-retail")
    globex = make_org("Globex", "globex")
    assignment = MembershipRole(organisation=acme, membership=make_member(acme), role=_role(globex))
    with pytest.raises(ValidationError):
        assignment.clean()


@pytest.mark.django_db
def test_membership_role_clean_accepts_consistent_links(make_org, make_member):
    org = make_org()
    assignment = MembershipRole(organisation=org, membership=make_member(org), role=_role(org))
    assignment.clean()


# --- TenantGroup (A3) --------------------------------------------------------


@pytest.mark.django_db
def test_group_defaults_to_active(make_org):
    group = _group(make_org())
    assert group.status == TenantGroup.Status.ACTIVE


@pytest.mark.django_db
def test_group_name_is_unique_case_insensitively_among_active_groups(make_org):
    org = make_org()
    _group(org, name="Ops")
    with pytest.raises(IntegrityError), transaction.atomic():
        _group(org, name="ops")


@pytest.mark.django_db
def test_archived_group_name_can_be_reused(make_org):
    org = make_org()
    _group(org, name="Ops", status=TenantGroup.Status.ARCHIVED)
    _group(org, name="Ops")
    assert TenantGroup.objects.filter(organisation=org, name="Ops").count() == 2


@pytest.mark.django_db
def test_group_status_check_rejects_unknown_value(make_org):
    with pytest.raises(IntegrityError), transaction.atomic():
        _group(make_org(), name="Ops", status="deleted")


# --- GroupMembership (A4, A5 cross-org) -------------------------------------


@pytest.mark.django_db
def test_same_member_cannot_join_a_group_twice(make_org, make_member):
    org = make_org()
    group = _group(org)
    member = make_member(org)
    GroupMembership.objects.create(organisation=org, group=group, membership=member)
    with pytest.raises(IntegrityError), transaction.atomic():
        GroupMembership.objects.create(organisation=org, group=group, membership=member)


@pytest.mark.django_db
def test_group_membership_clean_rejects_group_from_another_organisation(make_org, make_member):
    acme = make_org("Acme Retail", "acme-retail")
    globex = make_org("Globex", "globex")
    link = GroupMembership(organisation=acme, group=_group(globex), membership=make_member(acme))
    with pytest.raises(ValidationError):
        link.clean()


@pytest.mark.django_db
def test_group_membership_clean_rejects_membership_from_another_organisation(make_org, make_member):
    acme = make_org("Acme Retail", "acme-retail")
    globex = make_org("Globex", "globex")
    link = GroupMembership(organisation=acme, group=_group(acme), membership=make_member(globex))
    with pytest.raises(ValidationError):
        link.clean()


# --- GroupRole (A5) ----------------------------------------------------------


@pytest.mark.django_db
def test_same_role_cannot_be_active_on_a_group_twice(make_org):
    org = make_org()
    group = _group(org)
    role = _role(org)
    GroupRole.objects.create(organisation=org, group=group, role=role)
    with pytest.raises(IntegrityError), transaction.atomic():
        GroupRole.objects.create(organisation=org, group=group, role=role)


@pytest.mark.django_db
def test_revoked_group_role_duplicates_are_allowed(make_org):
    org = make_org()
    group = _group(org)
    role = _role(org)
    GroupRole.objects.create(
        organisation=org, group=group, role=role, status=GroupRole.Status.REVOKED
    )
    GroupRole.objects.create(
        organisation=org, group=group, role=role, status=GroupRole.Status.REVOKED
    )
    assert GroupRole.objects.filter(group=group).count() == 2


@pytest.mark.django_db
def test_group_role_status_check_rejects_unknown_value(make_org):
    org = make_org()
    with pytest.raises(IntegrityError), transaction.atomic():
        GroupRole.objects.create(
            organisation=org, group=_group(org), role=_role(org), status="archived"
        )


@pytest.mark.django_db
def test_group_role_clean_rejects_cross_organisation_group_and_role(make_org):
    acme = make_org("Acme Retail", "acme-retail")
    globex = make_org("Globex", "globex")
    link = GroupRole(organisation=acme, group=_group(globex), role=_role(acme))
    with pytest.raises(ValidationError):
        link.clean()
    link = GroupRole(organisation=acme, group=_group(acme), role=_role(globex))
    with pytest.raises(ValidationError):
        link.clean()
