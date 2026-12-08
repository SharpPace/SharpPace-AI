"""Task 3.12 — OrganisationOwnership model tests (OW1, OW2).

Written before the implementation (CLAUDE.md section 4, step 4). Until
`OrganisationOwnership` exists in `organisations.models`, the import below fails
with ImportError. That is the expected red state.

Decisions these tests encode (proposal in Markdown, awaiting project-owner
approval; the owner may change any of them, and the tests change with them):

- OW1: `OrganisationOwnership` is separate from roles. It has `organisation` FK
  CASCADE (related "ownerships"), `membership` FK PROTECT (related "ownerships"),
  `status` active/ended with a CHECK, `started_at` (default `timezone.now`),
  nullable `ended_at`. Inherits `BaseModel`.
- OW2: at most one ACTIVE ownership per (organisation, membership) (partial unique).
  Ended ownerships stay as history. `clean()` rejects a membership from another
  organisation.
"""

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models.deletion import CASCADE, PROTECT, ProtectedError
from django.utils import timezone

from core.models import BaseModel
from organisations.models import Organisation, OrganisationMembership, OrganisationOwnership
from organisations.tests.helpers import make_member, make_org


@pytest.mark.unit
def test_ownership_inherits_base_model():
    assert issubclass(OrganisationOwnership, BaseModel)


@pytest.mark.unit
def test_foreign_key_rules_and_related_names():
    organisation = OrganisationOwnership._meta.get_field("organisation")
    membership = OrganisationOwnership._meta.get_field("membership")
    assert organisation.remote_field.on_delete is CASCADE
    assert organisation.remote_field.related_name == "ownerships"
    assert membership.remote_field.on_delete is PROTECT
    assert membership.remote_field.related_name == "ownerships"


@pytest.mark.unit
def test_status_defaults_and_timestamps():
    status = OrganisationOwnership._meta.get_field("status")
    assert status.default == OrganisationOwnership.Status.ACTIVE
    assert set(OrganisationOwnership.Status.values) == {"active", "ended"}
    assert OrganisationOwnership._meta.get_field("started_at").default is timezone.now
    ended_at = OrganisationOwnership._meta.get_field("ended_at")
    assert ended_at.null is True
    assert ended_at.blank is True


@pytest.mark.unit
def test_declared_constraints_and_ordering():
    names = {constraint.name for constraint in OrganisationOwnership._meta.constraints}
    assert {"organisation_ownership_active_unique", "organisation_ownership_status_valid"} <= names
    assert OrganisationOwnership._meta.ordering == ["-started_at"]


@pytest.mark.django_db
def test_new_ownership_is_active_and_started_now():
    org = make_org()
    ownership = OrganisationOwnership.objects.create(
        organisation=org, membership=make_member(org, "owner@example.com")
    )
    assert ownership.status == OrganisationOwnership.Status.ACTIVE
    assert ownership.started_at is not None
    assert ownership.ended_at is None


@pytest.mark.django_db
def test_second_active_ownership_for_the_same_membership_is_rejected():
    org = make_org()
    member = make_member(org, "owner@example.com")
    OrganisationOwnership.objects.create(organisation=org, membership=member)
    with pytest.raises(IntegrityError), transaction.atomic():
        OrganisationOwnership.objects.create(organisation=org, membership=member)


@pytest.mark.django_db
def test_ended_ownerships_are_kept_and_may_repeat():
    org = make_org()
    member = make_member(org, "owner@example.com")
    OrganisationOwnership.objects.create(
        organisation=org, membership=member, status=OrganisationOwnership.Status.ENDED
    )
    OrganisationOwnership.objects.create(
        organisation=org, membership=member, status=OrganisationOwnership.Status.ENDED
    )
    OrganisationOwnership.objects.create(organisation=org, membership=member)
    assert OrganisationOwnership.objects.filter(membership=member).count() == 3


@pytest.mark.django_db
def test_status_check_rejects_unknown_value():
    org = make_org()
    with pytest.raises(IntegrityError), transaction.atomic():
        OrganisationOwnership.objects.create(
            organisation=org, membership=make_member(org, "owner@example.com"), status="suspended"
        )


@pytest.mark.django_db
def test_clean_rejects_a_membership_from_another_organisation():
    acme = make_org("Acme Retail", "acme-retail")
    globex = make_org("Globex", "globex")
    ownership = OrganisationOwnership(
        organisation=acme, membership=make_member(globex, "owner@example.com")
    )
    with pytest.raises(ValidationError):
        ownership.clean()


@pytest.mark.django_db
def test_clean_accepts_a_membership_from_the_same_organisation():
    org = make_org()
    OrganisationOwnership(
        organisation=org, membership=make_member(org, "owner@example.com")
    ).clean()


@pytest.mark.django_db
def test_membership_with_ownership_cannot_be_hard_deleted():
    org = make_org()
    member = make_member(org, "owner@example.com")
    OrganisationOwnership.objects.create(organisation=org, membership=member)
    with pytest.raises(ProtectedError):
        OrganisationMembership.objects.filter(pk=member.pk).delete()
    assert Organisation.objects.filter(pk=org.pk).exists()
