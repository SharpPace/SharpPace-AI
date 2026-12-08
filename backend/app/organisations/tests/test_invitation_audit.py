"""Task 3.06 — invitation audit wiring tests (A10, PW9).

Added beyond the table in the consolidated proposal, because A10 requires invitation
events and the coverage gate needs them tested.

Written before the implementation (CLAUDE.md section 4, step 4). The 3.03 service
functions exist, but they do not write audit events until 3.06 wires them. The
assertions below are the expected red state.

Decisions these tests encode (proposal in Markdown, awaiting project-owner
approval; the owner may change any of them, and the tests change with them):

- A10 / PW9: `create_invitation`, `accept_invitation` and `revoke_invitation` each
  write one `AuthorizationAuditEvent` with `invitation.created`,
  `invitation.accepted` or `invitation.revoked`, `target_type="invitation"`, and
  `target_ref=str(invitation.public_id)`.
- The raw invitation token never appears in any audit field. Failed operations write
  no event.
- The audit model is read with `apps.get_model`, not imported. Domain apps may not
  import each other (`core/tests/test_app_structure.py`).
"""

import pytest
from django.apps import apps
from django.contrib.auth import get_user_model
from django.db import models

from core.exceptions import DomainPermissionError
from organisations.services import accept_invitation, create_invitation, revoke_invitation
from organisations.tests.helpers import grant_members_invite

PASSWORD = "Correct-Horse-9-battery"  # noqa: S105 - test fixture


def _audit(event_type):
    audit_model = apps.get_model("audit", "AuthorizationAuditEvent")
    return audit_model.objects.filter(event_type=event_type)


def _make_active_member(organisation, email):
    """An active member who holds members.invite (Task 3.11 gate)."""
    user = get_user_model().objects.create_user(email=email, password=PASSWORD)
    membership_model = apps.get_model("organisations", "OrganisationMembership")
    membership = membership_model.objects.create(organisation=organisation, user=user)
    return grant_members_invite(organisation, membership)


def _make_org(name="Acme Retail", slug="acme-retail"):
    organisation_model = apps.get_model("organisations", "Organisation")
    return organisation_model.objects.create(name=name, slug=slug)


@pytest.mark.django_db
def test_creating_an_invitation_writes_invitation_created_event():
    org = _make_org()
    inviter = _make_active_member(org, "inviter@example.com")
    invitation, raw = create_invitation(
        organisation=org, inviter=inviter.user, email="newcomer@example.com"
    )
    event = _audit("invitation.created").get()
    assert event.organisation_id == org.pk
    assert event.actor_membership_id == inviter.pk
    assert event.target_type == "invitation"
    assert event.target_ref == str(invitation.public_id)


@pytest.mark.django_db
def test_raw_invitation_token_never_appears_in_audit_fields():
    org = _make_org()
    inviter = _make_active_member(org, "inviter@example.com")
    _, raw = create_invitation(organisation=org, inviter=inviter.user, email="newcomer@example.com")
    for event in apps.get_model("audit", "AuthorizationAuditEvent").objects.all():
        stored = " ".join(
            str(getattr(event, field.attname))
            for field in event._meta.concrete_fields
            if not isinstance(field, models.ForeignKey)
        )
        assert raw not in stored
        assert raw not in str(event.context)


@pytest.mark.django_db
def test_accepting_an_invitation_writes_invitation_accepted_event():
    org = _make_org()
    inviter = _make_active_member(org, "inviter@example.com")
    invitation, raw = create_invitation(
        organisation=org, inviter=inviter.user, email="newcomer@example.com"
    )
    newcomer = get_user_model().objects.create_user(email="newcomer@example.com", password=PASSWORD)
    accept_invitation(raw_token=raw, user=newcomer)
    event = _audit("invitation.accepted").get()
    assert event.target_type == "invitation"
    assert event.target_ref == str(invitation.public_id)


@pytest.mark.django_db
def test_revoking_an_invitation_writes_invitation_revoked_event():
    org = _make_org()
    inviter = _make_active_member(org, "inviter@example.com")
    invitation, _ = create_invitation(
        organisation=org, inviter=inviter.user, email="newcomer@example.com"
    )
    revoke_invitation(invitation=invitation, actor=inviter.user)
    event = _audit("invitation.revoked").get()
    assert event.target_ref == str(invitation.public_id)


@pytest.mark.django_db
def test_refused_revocation_writes_no_event():
    org = _make_org()
    inviter = _make_active_member(org, "inviter@example.com")
    outsider = get_user_model().objects.create_user(email="outsider@example.com", password=PASSWORD)
    invitation, _ = create_invitation(
        organisation=org, inviter=inviter.user, email="newcomer@example.com"
    )
    with pytest.raises(DomainPermissionError):
        revoke_invitation(invitation=invitation, actor=outsider)
    assert _audit("invitation.revoked").count() == 0
