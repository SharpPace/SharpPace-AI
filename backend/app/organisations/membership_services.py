"""Membership reinstatement (Task 5.03, O-2).

Suspend and remove are in organisations/services.py (3.12). Reinstatement is the only
membership update the API exposes.
"""

from django.db import transaction

from core import authorization
from core.audit import record_authorization_event
from core.exceptions import DomainConflictError, DomainPermissionError
from organisations.models import OrganisationMembership
from organisations.services import _active_membership, _bump_membership_version


@transaction.atomic
def reinstate_membership(*, organisation, membership, actor):
    """Return a suspended membership to active. Needs members.update (C-1, O-2)."""
    actor_membership = _active_membership(organisation, actor)
    if actor_membership is None or not authorization.has_tenant_permission(
        membership=actor_membership, permission_key="members.update"
    ):
        raise DomainPermissionError("You cannot manage members of this organisation.")
    if membership.status != OrganisationMembership.Status.SUSPENDED:
        raise DomainConflictError("Only a suspended membership can be reinstated.")

    membership.status = OrganisationMembership.Status.ACTIVE
    membership.save(update_fields=["status", "updated_at"])
    _bump_membership_version(membership)
    record_authorization_event(
        event_type="membership.reinstated",
        organisation=organisation,
        actor_membership=actor_membership,
        target_type="membership",
        target_ref=str(membership.public_id),
    )
    return membership
