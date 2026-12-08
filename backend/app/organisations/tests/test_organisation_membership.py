"""Task 3.02 — Organisation membership model tests.

Written before the implementation (CLAUDE.md section 4, step 4). Until the
`OrganisationMembership` model exists in `organisations.models`, the import
below fails with ImportError. That is the expected red state.

Decisions these tests encode (proposal in Markdown, awaiting project-owner
approval; the owner may change any of them, and the tests change with them):

- M1: Model `OrganisationMembership` in the existing `organisations` app. It is
  the join between a global `user.User` and an `Organisation` (the tenant). The
  logical ERD (database-erd-logical.md) calls this entity `TenantMembership`;
  the approved Phase 1 app map keeps tenant membership inside `organisations`.
- M2: Integer primary key (BigAutoField) plus a unique, non-editable UUID
  `public_id`, mirroring `user.User` and `Organisation`.
- M3: `organisation` is a required FK to `Organisation`, on_delete CASCADE
  (a membership is a child record of its tenant; the tenant is never hard
  deleted in normal flow — closure is a status transition — so cascade only
  applies to an exceptional hard delete), related_name "memberships".
- M4: `user` is a required FK to AUTH_USER_MODEL, on_delete PROTECT. A global
  user carrying a live membership cannot be hard deleted; offboarding revokes
  the membership (status), it does not delete the user (ERD section 4 uses
  ON DELETE RESTRICT for membership references; section 17 keeps the global
  user on member removal). related_name "organisation_memberships".
- M5: `status` is a TextChoices field: active, suspended, revoked, expired.
  Default active. A database CheckConstraint rejects any other value. The
  pre-acceptance `invited` state is NOT a membership status here: a pending
  invitation lives in `TenantInvitation` (Task 3.03).
- M6: `joined_at` is a nullable DateTimeField recording when the membership
  became active. It is set by the creation/acceptance flow, not auto_now_add,
  so it is null until then.
- M7: `authorization_version` is a PositiveIntegerField default 1, bumped when
  a membership's effective authorization changes (status, group or role
  changes) so caches and sessions can be invalidated (rbac-design.md sections
  6 and 17). It is part of the membership row from the start.
- M8: No `role` field on the membership. Direct role assignment is a separate
  table (`MembershipRole`, Task 3.06); group-inherited roles come later too.
  No `invitation`/`invitation_status` field either (Task 3.03).
- M9: Inherits `core.models.BaseModel` (created_at/updated_at). It does NOT
  inherit SoftDeleteModel — revocation is a status transition, not a deletion.
- M10: Uniqueness is one durable row per (organisation, user), enforced by a
  database UniqueConstraint. Membership history is kept by changing status, not
  by inserting duplicate rows (ERD section 4).

Unit cases need no database. Cases marked `django_db` need the Compose
PostgreSQL service on the port in .env.

Host-side run (from the repo root):
  scripts/run-backend-tests.ps1 organisations/tests/test_organisation_membership.py
Or from backend/app/:
  python -m pytest organisations/tests/test_organisation_membership.py
"""

import uuid

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import CheckConstraint, UniqueConstraint
from django.db.models.deletion import ProtectedError

from core.models import BaseModel
from organisations.models import Organisation, OrganisationMembership

PASSWORD = "Correct-Horse-9-battery"  # noqa: S105 - test fixture


def _make_user(email="member@example.com"):
    return get_user_model().objects.create_user(email=email, password=PASSWORD)


def _make_org(name="Acme Retail", slug="acme-retail"):
    return Organisation.objects.create(name=name, slug=slug)


# --- Model configuration (unit, no database) -------------------------------


@pytest.mark.unit
def test_model_lives_in_organisations_app():
    assert OrganisationMembership._meta.app_label == "organisations"


@pytest.mark.unit
def test_primary_key_is_integer_and_public_id_is_unique_uuid():
    assert OrganisationMembership._meta.pk.get_internal_type() == "BigAutoField"
    public_id = OrganisationMembership._meta.get_field("public_id")
    assert public_id.unique is True
    assert public_id.editable is False
    assert public_id.default is uuid.uuid4


@pytest.mark.unit
def test_inherits_shared_base_model_for_timestamps():
    assert issubclass(OrganisationMembership, BaseModel)
    assert OrganisationMembership._meta.get_field("created_at").auto_now_add is True
    assert OrganisationMembership._meta.get_field("updated_at").auto_now is True


@pytest.mark.unit
def test_organisation_fk_is_required_cascade_child_of_tenant():
    organisation = OrganisationMembership._meta.get_field("organisation")
    assert organisation.get_internal_type() == "ForeignKey"
    assert organisation.null is False
    assert organisation.remote_field.on_delete.__name__ == "CASCADE"
    assert organisation.remote_field.related_name == "memberships"
    assert organisation.related_model is Organisation


@pytest.mark.unit
def test_user_fk_is_required_and_protected():
    user = OrganisationMembership._meta.get_field("user")
    assert user.get_internal_type() == "ForeignKey"
    assert user.null is False
    # A user with a live membership cannot be hard deleted (M4).
    assert user.remote_field.on_delete.__name__ == "PROTECT"
    assert user.remote_field.related_name == "organisation_memberships"
    assert user.related_model is get_user_model()


@pytest.mark.unit
def test_status_choices_and_default():
    status = OrganisationMembership._meta.get_field("status")
    values = {value for value, _label in status.choices}
    assert values == {"active", "suspended", "revoked", "expired"}
    assert status.default == "active"


@pytest.mark.unit
def test_joined_at_is_nullable():
    joined_at = OrganisationMembership._meta.get_field("joined_at")
    assert joined_at.get_internal_type() == "DateTimeField"
    assert joined_at.null is True


@pytest.mark.unit
def test_authorization_version_defaults_to_one():
    field = OrganisationMembership._meta.get_field("authorization_version")
    assert field.get_internal_type() == "PositiveIntegerField"
    assert field.default == 1


@pytest.mark.unit
def test_no_role_or_invitation_fields_yet():
    # Role assignment is a separate table (MembershipRole, Task 3.06); the
    # invitation lifecycle lives in TenantInvitation (Task 3.03). Neither is a
    # field on the membership (M8).
    field_names = {f.name for f in OrganisationMembership._meta.get_fields()}
    assert "role" not in field_names
    assert "invitation" not in field_names
    assert "invitation_status" not in field_names


@pytest.mark.unit
def test_unique_membership_constraint_declared():
    match = [
        c
        for c in OrganisationMembership._meta.constraints
        if isinstance(c, UniqueConstraint) and c.name == "organisation_membership_unique"
    ]
    assert len(match) == 1
    assert set(match[0].fields) == {"organisation", "user"}


@pytest.mark.unit
def test_status_check_constraint_declared():
    assert any(
        isinstance(c, CheckConstraint) and c.name == "organisation_membership_status_valid"
        for c in OrganisationMembership._meta.constraints
    )


# --- Behaviour (database) --------------------------------------------------


@pytest.mark.django_db
def test_create_sets_defaults():
    org = _make_org()
    user = _make_user()
    membership = OrganisationMembership.objects.create(organisation=org, user=user)
    assert membership.status == "active"
    assert isinstance(membership.public_id, uuid.UUID)
    assert membership.created_at is not None
    assert membership.updated_at is not None
    assert membership.authorization_version == 1
    assert membership.joined_at is None


@pytest.mark.django_db
def test_str_identifies_user_and_organisation():
    org = _make_org()
    user = _make_user()
    membership = OrganisationMembership.objects.create(organisation=org, user=user)
    text = str(membership)
    assert str(user) in text
    assert str(org) in text


@pytest.mark.django_db
def test_is_active_property_tracks_status():
    org = _make_org()
    user = _make_user()
    membership = OrganisationMembership.objects.create(organisation=org, user=user)
    assert membership.is_active is True
    membership.status = "suspended"
    assert membership.is_active is False


@pytest.mark.django_db
def test_membership_is_unique_per_user_per_organisation():
    org = _make_org()
    user = _make_user()
    OrganisationMembership.objects.create(organisation=org, user=user)
    with pytest.raises(IntegrityError), transaction.atomic():
        OrganisationMembership.objects.create(organisation=org, user=user)


@pytest.mark.django_db
def test_same_user_can_belong_to_different_organisations():
    user = _make_user()
    org_a = _make_org(name="Acme", slug="acme")
    org_b = _make_org(name="Globex", slug="globex")
    OrganisationMembership.objects.create(organisation=org_a, user=user)
    OrganisationMembership.objects.create(organisation=org_b, user=user)
    assert OrganisationMembership.objects.filter(user=user).count() == 2


@pytest.mark.django_db
def test_different_users_can_belong_to_the_same_organisation():
    org = _make_org()
    user_a = _make_user(email="a@example.com")
    user_b = _make_user(email="b@example.com")
    OrganisationMembership.objects.create(organisation=org, user=user_a)
    OrganisationMembership.objects.create(organisation=org, user=user_b)
    assert OrganisationMembership.objects.filter(organisation=org).count() == 2


@pytest.mark.django_db
def test_invalid_status_rejected_by_full_clean():
    org = _make_org()
    user = _make_user()
    membership = OrganisationMembership(organisation=org, user=user, status="bogus")
    with pytest.raises(ValidationError):
        membership.full_clean()


@pytest.mark.django_db
def test_invalid_status_rejected_by_database_constraint():
    org = _make_org()
    user = _make_user()
    membership = OrganisationMembership.objects.create(organisation=org, user=user)
    # .update() bypasses model validation and choices, so this reaches the DB
    # CheckConstraint directly.
    with pytest.raises(IntegrityError), transaction.atomic():
        OrganisationMembership.objects.filter(pk=membership.pk).update(status="bogus")


@pytest.mark.django_db
def test_deleting_user_with_live_membership_is_protected():
    org = _make_org()
    user = _make_user()
    OrganisationMembership.objects.create(organisation=org, user=user)
    with pytest.raises(ProtectedError), transaction.atomic():
        user.delete()


@pytest.mark.django_db
def test_deleting_organisation_cascades_its_memberships():
    org = _make_org()
    user = _make_user()
    membership = OrganisationMembership.objects.create(organisation=org, user=user)
    pk = membership.pk
    org.delete()
    assert not OrganisationMembership.objects.filter(pk=pk).exists()


@pytest.mark.django_db
def test_status_transition_does_not_delete_the_row():
    org = _make_org()
    user = _make_user()
    membership = OrganisationMembership.objects.create(organisation=org, user=user)
    membership.status = "revoked"
    membership.save(update_fields=["status"])
    membership.refresh_from_db()
    assert membership.status == "revoked"
    assert OrganisationMembership.objects.filter(pk=membership.pk).exists()


@pytest.mark.django_db
def test_authorization_version_can_be_incremented():
    org = _make_org()
    user = _make_user()
    membership = OrganisationMembership.objects.create(organisation=org, user=user)
    membership.authorization_version += 1
    membership.save(update_fields=["authorization_version"])
    membership.refresh_from_db()
    assert membership.authorization_version == 2
