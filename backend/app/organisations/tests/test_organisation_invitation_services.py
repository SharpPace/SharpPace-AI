"""Task 3.03 — Organisation invitation service tests.

Written before the implementation (CLAUDE.md section 4, step 4). Until
`organisations.services` exists with the functions below, the import fails with
ModuleNotFoundError. That is the expected red state.

Decisions these tests encode (proposal in Markdown, awaiting project-owner
approval; the owner may change any of them, and the tests change with them):

- S1: `create_invitation(*, organisation, inviter, email, now=None)` returns
  `(invitation, raw_token)`. The raw token is returned once and never stored.
  The invitation stores only its SHA-256 digest (I6).
- S2: Only an ACTIVE membership in the organisation may invite. Inviting
  requires the organisation to be active. Finer invite permissions are Task 3.11.
- S3: TTL is `INVITATION_TTL = timedelta(days=7)`.
- S4: Duplicates are refused, not refreshed. An active member's email gives
  `already_member`. A second pending invitation for the same email (case-
  insensitive) gives `invitation_already_pending`.
- S5: `accept_invitation(*, raw_token, user, now=None)` locks the invitation row,
  then checks in this order: token matches a row (else `invalid_invitation`);
  status pending (else `invitation_not_pending`); not expired (else
  `invitation_expired`); user's email equals the invited email (else
  `invitation_email_mismatch`, permission_denied); organisation active (else
  `organisation_not_active`); no existing membership that is active
  (`already_member`) or non-active (`membership_not_reactivatable`, because
  reactivation is an audited flow for a later task). On success it creates an
  active membership with joined_at = now and marks the invitation accepted.
- S6: `revoke_invitation(*, invitation, actor, now=None)` requires the actor to
  hold an ACTIVE membership in the organisation (else permission_denied). Only a
  pending invitation may be revoked (else `invitation_not_pending`).
- S7: `expire_stale_invitations(*, now=None)` marks every pending invitation whose
  expires_at is at or before now as expired and returns the count. Acceptance of
  an expired invitation is refused even before this sweep runs.
- S8: Domain errors use the project's DomainError classes (core/exceptions.py):
  validation, conflict and permission-denied. Messages are safe and do not reveal
  whether an email is a member or whether a token exists beyond "invalid".

Unit cases need no database. Cases marked `django_db` need the Compose
PostgreSQL service on the port in .env.

Host-side run (from the repo root):
  scripts/run-backend-tests.ps1 organisations/tests/test_organisation_invitation_services.py
Or from backend/app/:
  python -m pytest organisations/tests/test_organisation_invitation_services.py
"""

import hashlib
from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone

from core.exceptions import DomainConflictError, DomainPermissionError, DomainValidationError
from organisations.models import Organisation, OrganisationInvitation, OrganisationMembership
from organisations.services import (
    INVITATION_TTL,
    accept_invitation,
    create_invitation,
    expire_stale_invitations,
    revoke_invitation,
)
from organisations.tests.helpers import grant_members_invite, grant_permission

PASSWORD = "Correct-Horse-9-battery"  # noqa: S105 - test fixture
NEWCOMER = "newcomer@example.com"


def _make_user(email):
    return get_user_model().objects.create_user(email=email, password=PASSWORD)


def _make_org(name="Acme Retail", slug="acme-retail", status="active"):
    return Organisation.objects.create(name=name, slug=slug, status=status)


def _member(org, user, status="active"):
    return OrganisationMembership.objects.create(
        organisation=org, user=user, status=status, joined_at=timezone.now()
    )


def _digest(raw):
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


@pytest.fixture
def now():
    return timezone.now()


@pytest.fixture
def org():
    return _make_org()


@pytest.fixture
def inviter(org):
    user = _make_user("inviter@example.com")
    # Task 3.11: create and revoke require members.invite. Granted here, not bypassed.
    grant_members_invite(org, _member(org, user))
    return user


# --- Constants (unit) ------------------------------------------------------


@pytest.mark.unit
def test_invitation_ttl_is_seven_days():
    assert INVITATION_TTL == timedelta(days=7)


# --- create_invitation -----------------------------------------------------


@pytest.mark.django_db
def test_create_returns_pending_invitation_with_expiry_and_inviter(org, inviter, now):
    invitation, _raw = create_invitation(organisation=org, inviter=inviter, email=NEWCOMER, now=now)
    assert invitation.status == "pending"
    assert invitation.inviter == inviter
    assert invitation.organisation == org
    assert invitation.invited_email == NEWCOMER
    assert invitation.expires_at == now + INVITATION_TTL


@pytest.mark.django_db
def test_create_returns_raw_token_and_stores_only_its_digest(org, inviter, now):
    invitation, raw = create_invitation(organisation=org, inviter=inviter, email=NEWCOMER, now=now)
    assert raw
    assert invitation.token_hash == _digest(raw)
    assert raw not in invitation.token_hash
    stored = OrganisationInvitation.objects.get(pk=invitation.pk)
    assert stored.token_hash == _digest(raw)


@pytest.mark.django_db
def test_raw_tokens_are_unique_per_invitation(org, inviter, now):
    _, first = create_invitation(organisation=org, inviter=inviter, email="a@example.com", now=now)
    _, second = create_invitation(organisation=org, inviter=inviter, email="b@example.com", now=now)
    assert first != second
    assert len(first) >= 32


@pytest.mark.django_db
def test_create_normalises_email(org, inviter, now):
    invitation, _ = create_invitation(
        organisation=org, inviter=inviter, email="  NewComer@Example.COM ", now=now
    )
    assert invitation.invited_email == NEWCOMER


@pytest.mark.django_db
def test_create_refused_for_non_member_inviter(org, now):
    outsider = _make_user("outsider@example.com")
    with pytest.raises(DomainPermissionError):
        create_invitation(organisation=org, inviter=outsider, email=NEWCOMER, now=now)
    assert OrganisationInvitation.objects.count() == 0


@pytest.mark.django_db
def test_create_refused_for_suspended_inviter_membership(org, now):
    suspended = _make_user("suspended@example.com")
    _member(org, suspended, status="suspended")
    with pytest.raises(DomainPermissionError):
        create_invitation(organisation=org, inviter=suspended, email=NEWCOMER, now=now)
    assert OrganisationInvitation.objects.count() == 0


@pytest.mark.django_db
def test_create_refused_when_organisation_not_active(now):
    org = _make_org(slug="suspended-org", status="suspended")
    inviter = _make_user("inviter@example.com")
    _member(org, inviter)
    with pytest.raises(DomainValidationError):
        create_invitation(organisation=org, inviter=inviter, email=NEWCOMER, now=now)
    assert OrganisationInvitation.objects.count() == 0


@pytest.mark.django_db
def test_create_refused_for_invalid_email(org, inviter, now):
    with pytest.raises(DomainValidationError):
        create_invitation(organisation=org, inviter=inviter, email="not-an-email", now=now)
    assert OrganisationInvitation.objects.count() == 0


@pytest.mark.django_db
def test_create_refused_when_email_is_already_an_active_member(org, inviter, now):
    existing = _make_user(NEWCOMER)
    _member(org, existing)
    with pytest.raises(DomainConflictError) as excinfo:
        create_invitation(organisation=org, inviter=inviter, email=NEWCOMER, now=now)
    assert excinfo.value.code == "conflict"
    assert OrganisationInvitation.objects.count() == 0


@pytest.mark.django_db
def test_create_refused_for_duplicate_pending_email_case_insensitive(org, inviter, now):
    create_invitation(organisation=org, inviter=inviter, email=NEWCOMER, now=now)
    with pytest.raises(DomainConflictError):
        create_invitation(organisation=org, inviter=inviter, email="NEWCOMER@example.com", now=now)
    assert OrganisationInvitation.objects.filter(status="pending").count() == 1


@pytest.mark.django_db
def test_new_invitation_allowed_after_previous_one_was_revoked(org, inviter, now):
    first, _ = create_invitation(organisation=org, inviter=inviter, email=NEWCOMER, now=now)
    revoke_invitation(invitation=first, actor=inviter, now=now)
    second, _ = create_invitation(organisation=org, inviter=inviter, email=NEWCOMER, now=now)
    assert second.pk != first.pk
    assert second.status == "pending"


# --- accept_invitation -----------------------------------------------------


@pytest.mark.django_db
def test_accept_creates_active_membership_and_marks_invitation_accepted(org, inviter, now):
    invitation, raw = create_invitation(organisation=org, inviter=inviter, email=NEWCOMER, now=now)
    newcomer = _make_user(NEWCOMER)
    membership = accept_invitation(raw_token=raw, user=newcomer, now=now)

    assert membership.organisation == org
    assert membership.user == newcomer
    assert membership.status == "active"
    assert membership.joined_at == now

    invitation.refresh_from_db()
    assert invitation.status == "accepted"
    assert invitation.accepted_at == now


@pytest.mark.django_db
def test_accept_is_single_use(org, inviter, now):
    _invitation, raw = create_invitation(organisation=org, inviter=inviter, email=NEWCOMER, now=now)
    newcomer = _make_user(NEWCOMER)
    accept_invitation(raw_token=raw, user=newcomer, now=now)
    with pytest.raises(DomainConflictError) as excinfo:
        accept_invitation(raw_token=raw, user=newcomer, now=now)
    assert excinfo.value.code == "conflict"


@pytest.mark.django_db
def test_accept_with_unknown_token_is_rejected(org, inviter, now):
    create_invitation(organisation=org, inviter=inviter, email=NEWCOMER, now=now)
    newcomer = _make_user(NEWCOMER)
    with pytest.raises(DomainValidationError):
        accept_invitation(raw_token="not-a-real-token", user=newcomer, now=now)  # noqa: S106 - test fixture
    assert not OrganisationMembership.objects.filter(user=newcomer).exists()


@pytest.mark.django_db
def test_accept_refused_after_expiry_and_leaves_status_pending(org, inviter, now):
    invitation, raw = create_invitation(organisation=org, inviter=inviter, email=NEWCOMER, now=now)
    newcomer = _make_user(NEWCOMER)
    later = now + INVITATION_TTL + timedelta(seconds=1)
    with pytest.raises(DomainValidationError):
        accept_invitation(raw_token=raw, user=newcomer, now=later)
    invitation.refresh_from_db()
    assert invitation.status == "pending"
    assert not OrganisationMembership.objects.filter(user=newcomer).exists()


@pytest.mark.django_db
def test_accept_refused_for_different_account_email(org, inviter, now):
    invitation, raw = create_invitation(organisation=org, inviter=inviter, email=NEWCOMER, now=now)
    someone_else = _make_user("someone-else@example.com")
    with pytest.raises(DomainPermissionError):
        accept_invitation(raw_token=raw, user=someone_else, now=now)
    invitation.refresh_from_db()
    assert invitation.status == "pending"
    assert not OrganisationMembership.objects.filter(user=someone_else).exists()


@pytest.mark.django_db
def test_accept_refused_for_revoked_invitation(org, inviter, now):
    invitation, raw = create_invitation(organisation=org, inviter=inviter, email=NEWCOMER, now=now)
    revoke_invitation(invitation=invitation, actor=inviter, now=now)
    newcomer = _make_user(NEWCOMER)
    with pytest.raises(DomainConflictError):
        accept_invitation(raw_token=raw, user=newcomer, now=now)
    assert not OrganisationMembership.objects.filter(user=newcomer).exists()


@pytest.mark.django_db
def test_accept_refused_when_organisation_is_not_active(org, inviter, now):
    _invitation, raw = create_invitation(organisation=org, inviter=inviter, email=NEWCOMER, now=now)
    org.status = "suspended"
    org.save(update_fields=["status"])
    newcomer = _make_user(NEWCOMER)
    with pytest.raises(DomainValidationError):
        accept_invitation(raw_token=raw, user=newcomer, now=now)
    assert not OrganisationMembership.objects.filter(user=newcomer).exists()


@pytest.mark.django_db
def test_accept_refused_when_user_already_actively_a_member(org, inviter, now):
    _invitation, raw = create_invitation(organisation=org, inviter=inviter, email=NEWCOMER, now=now)
    newcomer = _make_user(NEWCOMER)
    _member(org, newcomer)
    with pytest.raises(DomainConflictError):
        accept_invitation(raw_token=raw, user=newcomer, now=now)


@pytest.mark.django_db
def test_accept_refused_for_previously_revoked_membership(org, inviter, now):
    _invitation, raw = create_invitation(organisation=org, inviter=inviter, email=NEWCOMER, now=now)
    newcomer = _make_user(NEWCOMER)
    _member(org, newcomer, status="revoked")
    # Reactivation is an audited flow for a later task; it must not happen silently here.
    with pytest.raises(DomainConflictError) as excinfo:
        accept_invitation(raw_token=raw, user=newcomer, now=now)
    assert excinfo.value.code == "conflict"
    assert OrganisationMembership.objects.get(user=newcomer).status == "revoked"


# --- revoke_invitation -----------------------------------------------------


@pytest.mark.django_db
def test_revoke_marks_pending_invitation_revoked(org, inviter, now):
    invitation, _ = create_invitation(organisation=org, inviter=inviter, email=NEWCOMER, now=now)
    revoke_invitation(invitation=invitation, actor=inviter, now=now)
    invitation.refresh_from_db()
    assert invitation.status == "revoked"
    assert invitation.revoked_at == now


@pytest.mark.django_db
def test_revoke_refused_for_non_member_actor(org, inviter, now):
    invitation, _ = create_invitation(organisation=org, inviter=inviter, email=NEWCOMER, now=now)
    outsider = _make_user("outsider@example.com")
    with pytest.raises(DomainPermissionError):
        revoke_invitation(invitation=invitation, actor=outsider, now=now)
    invitation.refresh_from_db()
    assert invitation.status == "pending"


@pytest.mark.django_db
def test_revoke_refused_for_accepted_invitation(org, inviter, now):
    invitation, raw = create_invitation(organisation=org, inviter=inviter, email=NEWCOMER, now=now)
    accept_invitation(raw_token=raw, user=_make_user(NEWCOMER), now=now)
    invitation.refresh_from_db()
    with pytest.raises(DomainConflictError):
        revoke_invitation(invitation=invitation, actor=inviter, now=now)


@pytest.mark.django_db
def test_revoke_refused_twice(org, inviter, now):
    invitation, _ = create_invitation(organisation=org, inviter=inviter, email=NEWCOMER, now=now)
    revoke_invitation(invitation=invitation, actor=inviter, now=now)
    invitation.refresh_from_db()
    with pytest.raises(DomainConflictError):
        revoke_invitation(invitation=invitation, actor=inviter, now=now)


# --- expire_stale_invitations ----------------------------------------------


@pytest.mark.django_db
def test_expire_marks_only_past_due_pending_invitations(org, inviter, now):
    old, _ = create_invitation(
        organisation=org, inviter=inviter, email="old@example.com", now=now - timedelta(days=8)
    )
    fresh, _ = create_invitation(
        organisation=org, inviter=inviter, email="fresh@example.com", now=now
    )
    count = expire_stale_invitations(now=now)
    assert count == 1
    old.refresh_from_db()
    fresh.refresh_from_db()
    assert old.status == "expired"
    assert fresh.status == "pending"


@pytest.mark.django_db
def test_expire_returns_zero_when_nothing_is_stale(org, inviter, now):
    create_invitation(organisation=org, inviter=inviter, email=NEWCOMER, now=now)
    assert expire_stale_invitations(now=now) == 0


# --- Task 3.11: members.invite gate on create and revoke (E4c) ---------------
# The gate runs after the organisation-status check (the existing refusal test
# expects DomainValidationError for a suspended organisation).


@pytest.mark.django_db
def test_create_refused_for_active_member_without_members_invite(org, now):
    viewer = _make_user("viewer@example.com")
    _member(org, viewer)
    with pytest.raises(DomainPermissionError):
        create_invitation(organisation=org, inviter=viewer, email=NEWCOMER, now=now)
    assert OrganisationInvitation.objects.count() == 0


@pytest.mark.django_db
def test_create_refused_for_member_holding_only_other_permissions(org, now):
    viewer = _make_user("viewer@example.com")
    grant_permission(org, _member(org, viewer), "members.view")
    with pytest.raises(DomainPermissionError):
        create_invitation(organisation=org, inviter=viewer, email=NEWCOMER, now=now)
    assert OrganisationInvitation.objects.count() == 0


@pytest.mark.django_db
def test_create_refused_when_members_invite_is_held_in_another_organisation(now):
    acme = _make_org()
    globex = _make_org(name="Globex", slug="globex")
    user = _make_user("both@example.com")
    grant_members_invite(globex, _member(globex, user))
    _member(acme, user)
    with pytest.raises(DomainPermissionError):
        create_invitation(organisation=acme, inviter=user, email=NEWCOMER, now=now)
    assert OrganisationInvitation.objects.count() == 0


@pytest.mark.django_db
def test_revoke_refused_for_active_member_without_members_invite(org, inviter, now):
    invitation, _ = create_invitation(organisation=org, inviter=inviter, email=NEWCOMER, now=now)
    viewer = _make_user("viewer@example.com")
    _member(org, viewer)
    with pytest.raises(DomainPermissionError):
        revoke_invitation(invitation=invitation, actor=viewer, now=now)
    invitation.refresh_from_db()
    assert invitation.status == OrganisationInvitation.Status.PENDING
