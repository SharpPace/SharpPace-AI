"""Organisation services (Task 3.03 onward).

Module-level functions raising core.exceptions.DomainError subclasses (PW4).
Imports only organisations, core, and user (PW2).
"""

import hashlib
import secrets
from datetime import timedelta

from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.db.models import F
from django.utils import timezone

from core import authorization
from core.audit import record_authorization_event
from core.exceptions import (
    DomainConflictError,
    DomainPermissionError,
    DomainValidationError,
)
from organisations.models import (
    Organisation,
    OrganisationInvitation,
    OrganisationMembership,
    OrganisationOwnership,
)
from user.models import normalize_email

INVITATION_TTL = timedelta(days=7)
_TOKEN_BYTES = 32


def _digest(raw_token):
    """Return the SHA-256 hex digest of a raw token. Never store the raw token."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _active_membership(organisation, user):
    """Return the user's active membership in the organisation, or None."""
    return (
        OrganisationMembership.objects.filter(
            organisation=organisation,
            user=user,
            status=OrganisationMembership.Status.ACTIVE,
        )
        .select_related("organisation")
        .first()
    )


def create_invitation(*, organisation, inviter, email, now=None):
    """Create a pending invitation and return (invitation, raw_token) (S1–S4)."""
    now = now or timezone.now()

    actor_membership = _active_membership(organisation, inviter)
    if actor_membership is None:
        raise DomainPermissionError("You cannot invite members to this organisation.")
    if organisation.status != Organisation.Status.ACTIVE:
        raise DomainValidationError("This organisation is not active.")
    if not authorization.has_tenant_permission(
        membership=actor_membership, permission_key="members.invite"
    ):
        raise DomainPermissionError("You do not have permission to manage invitations.")

    email = normalize_email(email or "")
    try:
        validate_email(email)
    except DjangoValidationError:
        raise DomainValidationError("Enter a valid email address.") from None

    already_member = OrganisationMembership.objects.filter(
        organisation=organisation,
        user__email__iexact=email,
        status=OrganisationMembership.Status.ACTIVE,
    ).exists()
    if already_member:
        raise DomainConflictError("That person is already a member of this organisation.")

    pending_exists = OrganisationInvitation.objects.filter(
        organisation=organisation,
        invited_email__iexact=email,
        status=OrganisationInvitation.Status.PENDING,
    ).exists()
    if pending_exists:
        raise DomainConflictError("An invitation for that email is already pending.")

    raw_token = secrets.token_urlsafe(_TOKEN_BYTES)
    try:
        with transaction.atomic():
            invitation = OrganisationInvitation.objects.create(
                organisation=organisation,
                inviter=inviter,
                invited_email=email,
                token_hash=_digest(raw_token),
                status=OrganisationInvitation.Status.PENDING,
                expires_at=now + INVITATION_TTL,
            )
            record_authorization_event(
                event_type="invitation.created",
                organisation=organisation,
                actor_membership=actor_membership,
                target_type="invitation",
                target_ref=str(invitation.public_id),
            )
    except IntegrityError:
        raise DomainConflictError("An invitation for that email is already pending.") from None
    return invitation, raw_token


def accept_invitation(*, raw_token, user, now=None):
    """Accept an invitation and return the new active membership (S5)."""
    now = now or timezone.now()
    digest = _digest(raw_token)

    with transaction.atomic():
        invitation = (
            OrganisationInvitation.objects.select_for_update()
            .select_related("organisation")
            .filter(token_hash=digest)
            .first()
        )
        if invitation is None:
            raise DomainValidationError("This invitation link is invalid.")
        if invitation.status != OrganisationInvitation.Status.PENDING:
            raise DomainConflictError("This invitation can no longer be used.")
        if invitation.expires_at <= now:
            raise DomainValidationError("This invitation has expired.")
        if normalize_email(user.email) != invitation.invited_email:
            raise DomainPermissionError("This invitation was issued to a different account.")
        if invitation.organisation.status != Organisation.Status.ACTIVE:
            raise DomainValidationError("This organisation is not active.")

        existing = OrganisationMembership.objects.filter(
            organisation=invitation.organisation, user=user
        ).first()
        if existing is not None:
            if existing.status == OrganisationMembership.Status.ACTIVE:
                raise DomainConflictError("You are already a member of this organisation.")
            raise DomainConflictError(
                "A previous membership exists and cannot be reactivated here."
            )

        membership = OrganisationMembership.objects.create(
            organisation=invitation.organisation,
            user=user,
            status=OrganisationMembership.Status.ACTIVE,
            joined_at=now,
        )
        invitation.status = OrganisationInvitation.Status.ACCEPTED
        invitation.accepted_at = now
        invitation.save(update_fields=["status", "accepted_at", "updated_at"])
        record_authorization_event(
            event_type="invitation.accepted",
            organisation=invitation.organisation,
            actor_membership=membership,
            target_type="invitation",
            target_ref=str(invitation.public_id),
        )
    return membership


@transaction.atomic
def revoke_invitation(*, invitation, actor, now=None):
    """Revoke a pending invitation (S6), locked against concurrent acceptance."""
    now = now or timezone.now()
    actor_membership = _active_membership(invitation.organisation, actor)
    if actor_membership is None:
        raise DomainPermissionError("You cannot manage invitations for this organisation.")
    if not authorization.has_tenant_permission(
        membership=actor_membership, permission_key="members.invite"
    ):
        raise DomainPermissionError("You do not have permission to manage invitations.")

    locked = (
        OrganisationInvitation.objects.select_for_update()
        .filter(pk=invitation.pk, organisation=invitation.organisation)
        .first()
    )
    if locked is None or locked.status != OrganisationInvitation.Status.PENDING:
        raise DomainConflictError("Only a pending invitation can be revoked.")
    locked.status = OrganisationInvitation.Status.REVOKED
    locked.revoked_at = now
    locked.save(update_fields=["status", "revoked_at", "updated_at"])
    # Keep the caller's in-memory instance in sync.
    invitation.status = locked.status
    invitation.revoked_at = locked.revoked_at
    record_authorization_event(
        event_type="invitation.revoked",
        organisation=invitation.organisation,
        actor_membership=actor_membership,
        target_type="invitation",
        target_ref=str(invitation.public_id),
    )


def expire_stale_invitations(*, now=None):
    """Mark every past-due pending invitation expired and return the count (S7)."""
    now = now or timezone.now()
    return OrganisationInvitation.objects.filter(
        status=OrganisationInvitation.Status.PENDING,
        expires_at__lte=now,
    ).update(status=OrganisationInvitation.Status.EXPIRED, updated_at=now)


# --- 3.12: ownership and offboarding ----------------------------------------


def _lock_organisation(organisation):
    """Lock the stable Organisation row to serialise ownership-changing transactions."""
    return Organisation.objects.select_for_update().get(pk=organisation.pk)


def _bump_membership_version(membership):
    OrganisationMembership.objects.filter(pk=membership.pk).update(
        authorization_version=F("authorization_version") + 1
    )


def _active_ownership_count(organisation):
    return OrganisationOwnership.objects.filter(
        organisation=organisation, status=OrganisationOwnership.Status.ACTIVE
    ).count()


def is_protected_owner(organisation, membership):
    return OrganisationOwnership.objects.filter(
        organisation=organisation,
        membership=membership,
        status=OrganisationOwnership.Status.ACTIVE,
    ).exists()


@transaction.atomic
def grant_ownership(*, organisation, membership, now=None):
    """Make an active membership an active owner (idempotent, serialized on org)."""
    now = now or timezone.now()
    _lock_organisation(organisation)
    if membership.organisation_id != organisation.id:
        raise DomainValidationError("The membership belongs to a different organisation.")
    if membership.status != OrganisationMembership.Status.ACTIVE:
        raise DomainValidationError("Only an active membership can hold ownership.")
    ownership, _created = OrganisationOwnership.objects.get_or_create(
        organisation=organisation,
        membership=membership,
        status=OrganisationOwnership.Status.ACTIVE,
        defaults={"started_at": now},
    )
    return ownership


def ensure_can_release_owner(organisation, membership):
    """Refuse to release the last active owner (OW4). Call inside _lock_organisation."""
    if is_protected_owner(organisation, membership) and _active_ownership_count(organisation) <= 1:
        raise DomainConflictError(
            "The last active owner cannot be removed; transfer ownership first."
        )


@transaction.atomic
def transfer_ownership(*, organisation, from_membership, to_membership, actor, now=None):
    """Transfer ownership to another active member, never dropping below one owner (OW5).

    `actor` is the User initiating the transfer and must hold active ownership.
    """
    now = now or timezone.now()
    _lock_organisation(organisation)

    actor_membership = _active_membership(organisation, actor)
    if actor_membership is None or not is_protected_owner(organisation, actor_membership):
        raise DomainPermissionError("Only an active owner can transfer ownership.")
    if not is_protected_owner(organisation, from_membership):
        raise DomainValidationError("The current owner is not an owner of this organisation.")
    if from_membership.id == to_membership.id:
        raise DomainValidationError("Choose a different successor.")
    if (
        to_membership.organisation_id != organisation.id
        or to_membership.status != OrganisationMembership.Status.ACTIVE
    ):
        raise DomainValidationError("The successor must be an active member of this organisation.")

    OrganisationOwnership.objects.get_or_create(
        organisation=organisation,
        membership=to_membership,
        status=OrganisationOwnership.Status.ACTIVE,
        defaults={"started_at": now},
    )
    OrganisationOwnership.objects.filter(
        organisation=organisation,
        membership=from_membership,
        status=OrganisationOwnership.Status.ACTIVE,
    ).update(status=OrganisationOwnership.Status.ENDED, ended_at=now, updated_at=now)

    _bump_membership_version(from_membership)
    _bump_membership_version(to_membership)
    record_authorization_event(
        event_type="ownership.transferred",
        organisation=organisation,
        actor_membership=actor_membership,
        target_type="membership",
        target_ref=str(to_membership.public_id),
        context={"from": str(from_membership.public_id)},
    )


def _change_membership_status(
    *, organisation, membership, actor, required_permission, new_status, event_type, now
):
    actor_membership = _active_membership(organisation, actor)
    if actor_membership is None or not authorization.has_tenant_permission(
        membership=actor_membership, permission_key=required_permission
    ):
        raise DomainPermissionError("You cannot manage members of this organisation.")
    if membership.organisation_id != organisation.id:
        raise DomainValidationError("The membership belongs to a different organisation.")
    if membership.status != OrganisationMembership.Status.ACTIVE:
        raise DomainConflictError("That membership is not active.")

    _lock_organisation(organisation)
    ensure_can_release_owner(organisation, membership)

    membership.status = new_status
    membership.save(update_fields=["status", "updated_at"])
    _bump_membership_version(membership)
    OrganisationOwnership.objects.filter(
        organisation=organisation,
        membership=membership,
        status=OrganisationOwnership.Status.ACTIVE,
    ).update(status=OrganisationOwnership.Status.ENDED, ended_at=now, updated_at=now)
    record_authorization_event(
        event_type=event_type,
        organisation=organisation,
        actor_membership=actor_membership,
        target_type="membership",
        target_ref=str(membership.public_id),
    )


@transaction.atomic
def revoke_membership(*, organisation, membership, actor, now=None):
    _change_membership_status(
        organisation=organisation,
        membership=membership,
        actor=actor,
        required_permission="members.remove",
        new_status=OrganisationMembership.Status.REVOKED,
        event_type="membership.revoked",
        now=now or timezone.now(),
    )


@transaction.atomic
def suspend_membership(*, organisation, membership, actor, now=None):
    _change_membership_status(
        organisation=organisation,
        membership=membership,
        actor=actor,
        required_permission="members.suspend",
        new_status=OrganisationMembership.Status.SUSPENDED,
        event_type="membership.suspended",
        now=now or timezone.now(),
    )
