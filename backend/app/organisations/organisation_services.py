"""Organisation lifecycle services (Task 5.02).

Create and rename an organisation. Invitations, membership changes and ownership
transfer stay in organisations/services.py (3.02 to 3.12).
"""

from django.db import IntegrityError, transaction
from django.utils import timezone

from core import authorization
from core.audit import record_domain_event
from core.exceptions import DomainConflictError, DomainPermissionError
from organisations.models import Organisation, OrganisationMembership
from organisations.services import grant_ownership, is_protected_owner

SLUG_IN_USE_MESSAGE = "That organisation slug is already in use."


@transaction.atomic
def create_organisation(*, name, slug, creator):
    """Create the organisation, make the creator an active owner, and instantiate system roles."""
    if Organisation.objects.filter(slug__iexact=slug).exists():
        raise DomainConflictError(SLUG_IN_USE_MESSAGE)
    try:
        with transaction.atomic():
            organisation = Organisation.objects.create(name=name, slug=slug, created_by=creator)
    except IntegrityError:
        raise DomainConflictError(SLUG_IN_USE_MESSAGE) from None

    membership = OrganisationMembership.objects.create(
        organisation=organisation,
        user=creator,
        status=OrganisationMembership.Status.ACTIVE,
        joined_at=timezone.now(),
    )
    authorization.instantiate_system_roles(organisation)
    owner_role = authorization.tenant_roles_queryset().get(
        organisation=organisation, role_key="owner", is_system=True
    )
    authorization.assign_role(
        membership=membership,
        role=owner_role,
        granted_by=membership,
        actor_is_owner=True,
    )
    grant_ownership(organisation=organisation, membership=membership)
    record_domain_event(
        event_type="organisation.created",
        entity_type="organisation",
        entity_ref=str(organisation.public_id),
        organisation_id=organisation.id,
        actor_user_id=creator.pk,
        actor_membership_id=membership.pk,
        redacted_payload={"status": organisation.status},
    )
    return organisation, membership


@transaction.atomic
def update_organisation(*, organisation, actor_membership, name):
    """Rename the organisation. Only an active owner may do this (C-1)."""
    if not is_protected_owner(organisation, actor_membership):
        raise DomainPermissionError("Only an owner can change the organisation profile.")
    organisation.name = name
    organisation.save(update_fields=["name", "updated_at"])
    record_domain_event(
        event_type="organisation.updated",
        entity_type="organisation",
        entity_ref=str(organisation.public_id),
        organisation_id=organisation.id,
        actor_membership_id=actor_membership.pk,
        redacted_payload={"name_changed": True},
    )
    return organisation
