"""Support-domain services (Phase 9)."""

from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from core.audit import record_domain_event
from core.exceptions import DomainConflictError, DomainRateLimitError, DomainValidationError
from support.models import OPEN_STATUSES, SUMMARY_MAX_LENGTH, SupportTicket, TicketSequence

# Public API of the support domain: other apps import workflows through this module only.
from support.workflows import (  # noqa: F401
    TRIGGER_RULES,
    assign_escalation,
    change_escalation_priority,
    decide_approval,
    expire_stale_approvals,
    open_escalation,
    record_approval_request,
    reopen_escalation,
    resolve_conversation_for_staff,
    resolve_escalation,
    return_to_ai,
    start_escalation,
)

_TICKET_FIELDS = frozenset({"conversation", "source", "priority", "category", "assigned_to"})


def _next_ticket_number(organisation):
    TicketSequence.objects.get_or_create(organisation=organisation)
    sequence = TicketSequence.objects.select_for_update().get(organisation=organisation)
    sequence.last_number += 1
    sequence.save(update_fields=["last_number", "updated_at"])
    return sequence.last_number


def create_ticket(*, organisation, customer, summary, **fields):
    """Create a ticket with the next per-organisation number.

    The number comes from a locked per-organisation counter inside the same
    transaction, so numbers are gap-free and a failed create does not use one.
    """
    unknown = set(fields) - _TICKET_FIELDS
    if unknown:
        raise TypeError(f"Unknown ticket fields: {sorted(unknown)}")
    with transaction.atomic():
        return SupportTicket.objects.create(
            organisation=organisation,
            customer=customer,
            summary=summary,
            ticket_number=_next_ticket_number(organisation),
            **fields,
        )


def create_ai_ticket_if_none_open(*, conversation, summary, **fields):
    """Return (ticket, created): the conversation's open AI ticket, or a new one.

    The partial unique index decides races: the loser's insert fails, its
    transaction is rolled back (no number used) and it returns the winner's ticket.
    """
    open_tickets = SupportTicket.objects.filter(
        conversation=conversation, source="ai", status__in=OPEN_STATUSES
    )
    existing = open_tickets.first()
    if existing is not None:
        return existing, False
    try:
        ticket = create_ticket(
            organisation=conversation.organisation,
            customer=conversation.customer,
            summary=summary,
            conversation=conversation,
            source="ai",
            **fields,
        )
    except IntegrityError:
        existing = open_tickets.first()
        if existing is None:
            raise
        return existing, False
    return ticket, True


# --- Staff tickets (Task 5.08) -------------------------------------------------

CATEGORY_MAX_LENGTH = 64
_UPDATABLE = frozenset({"status", "priority", "assigned_to", "resolution_notes"})
# Closed is terminal; a resolved ticket may be reopened or closed.
_TICKET_MOVES = {
    "open": {"in_progress", "waiting_customer", "resolved", "closed"},
    "in_progress": {"open", "waiting_customer", "resolved", "closed"},
    "waiting_customer": {"open", "in_progress", "resolved", "closed"},
    "resolved": {"open", "in_progress", "closed"},
    "closed": set(),
}


def _check_actor(organisation_id, actor):
    if actor is None or actor.organisation_id != organisation_id:
        raise DomainValidationError("A member of this organisation must make this change.")
    if actor.status != "active":
        raise DomainValidationError("Only an active member can make this change.")


def _check_assignee(organisation_id, assignee):
    if assignee is not None and (
        assignee.organisation_id != organisation_id or assignee.status != "active"
    ):
        raise DomainValidationError("The assignee must be an active member of this organisation.")


def _check_priority(priority):
    if priority not in SupportTicket.Priority.values:
        raise DomainValidationError("Unknown ticket priority.")


def _audit(ticket, event_type, actor, payload):
    record_domain_event(
        event_type=event_type,
        entity_type="ticket",
        entity_ref=str(ticket.public_id),
        organisation_id=ticket.organisation_id,
        actor_type="member",
        actor_membership_id=actor.pk,
        actor_user_id=actor.user_id,
        redacted_payload=payload,
    )


def create_staff_ticket(
    *,
    organisation,
    actor,
    summary,
    customer=None,
    conversation=None,
    priority="normal",
    category=None,
    assigned_to=None,
):
    """Create a ticket on behalf of staff (source `staff`) and return it.

    The customer comes from the conversation (a different `customer` is refused)
    or is given directly. Every reference must belong to the organisation. The
    audit event holds the ticket number, source and priority, never the summary.
    """
    _check_actor(organisation.pk, actor)
    if not summary or not summary.strip() or len(summary) > SUMMARY_MAX_LENGTH:
        raise DomainValidationError(f"A summary is 1 to {SUMMARY_MAX_LENGTH} characters.")
    _check_priority(priority)
    if category is not None and len(category) > CATEGORY_MAX_LENGTH:
        raise DomainValidationError(f"A category is at most {CATEGORY_MAX_LENGTH} characters.")
    _check_assignee(organisation.pk, assigned_to)
    for reference in (conversation, customer):
        if reference is not None and reference.organisation_id != organisation.pk:
            raise DomainValidationError("References must belong to this organisation.")
    if conversation is not None:
        if customer is not None and customer.pk != conversation.customer_id:
            raise DomainValidationError("The customer must be the conversation's customer.")
        customer = conversation.customer
    if customer is None:
        raise DomainValidationError("A ticket needs a conversation or a customer.")
    with transaction.atomic():
        ticket = create_ticket(
            organisation=organisation,
            customer=customer,
            summary=summary,
            conversation=conversation,
            source="staff",
            priority=priority,
            category=category or None,
            assigned_to=assigned_to,
        )
        _audit(
            ticket,
            "ticket.created",
            actor,
            {"ticket_number": ticket.ticket_number, "source": "staff", "priority": ticket.priority},
        )
    return ticket


def _validate_changes(ticket, actor, changes):
    unknown = set(changes) - _UPDATABLE
    if unknown:
        raise TypeError(f"Unknown ticket fields: {sorted(unknown)}")
    if not changes:
        raise DomainValidationError("Nothing to update.")
    _check_actor(ticket.organisation_id, actor)
    if "priority" in changes:
        _check_priority(changes["priority"])
    if "status" in changes and changes["status"] not in SupportTicket.Status.values:
        raise DomainValidationError("Unknown ticket status.")
    if "resolution_notes" in changes:
        notes = changes["resolution_notes"]
        if not isinstance(notes, str) or len(notes) > SUMMARY_MAX_LENGTH:
            raise DomainValidationError(f"Notes are at most {SUMMARY_MAX_LENGTH} characters.")
    if "assigned_to" in changes:
        _check_assignee(ticket.organisation_id, changes["assigned_to"])


def _apply_status(locked, new_status):
    if new_status not in _TICKET_MOVES[locked.status]:
        raise DomainConflictError(f"Cannot move a ticket from {locked.status} to {new_status}.")
    if new_status == "resolved":
        locked.resolved_at = timezone.now()
    elif new_status in ("open", "in_progress"):
        locked.resolved_at = None
    locked.status = new_status


def update_ticket(ticket, *, actor, **changes):
    """Change a ticket's status, priority, assignee or resolution notes; return it.

    Decided on the locked row, not the caller's copy. A value equal to the current
    one is not a change; when nothing changes no write or audit event happens.
    Resolving stamps `resolved_at`, reopening clears it. Reopening beside another
    open AI ticket for the same conversation is a DomainConflictError.
    """
    _validate_changes(ticket, actor, changes)
    try:
        with transaction.atomic():
            locked = SupportTicket.objects.select_for_update().get(pk=ticket.pk)
            payload, changed = {}, []
            for field in ("status", "priority", "assigned_to", "resolution_notes"):
                if field not in changes or getattr(locked, field) == changes[field]:
                    continue
                changed.append(field)
                if field == "status":
                    payload.update(from_status=locked.status, to_status=changes[field])
                    _apply_status(locked, changes[field])
                else:
                    setattr(locked, field, changes[field])
                if field == "priority":
                    payload["priority"] = locked.priority
                elif field == "assigned_to":
                    payload["assigned_to"] = (
                        str(locked.assigned_to.public_id) if locked.assigned_to else None
                    )
            if changed:
                locked.save(update_fields=[*changed, "resolved_at", "updated_at"])
                _audit(locked, "ticket.updated", actor, {"fields": sorted(changed), **payload})
    except IntegrityError as exc:
        raise DomainConflictError("The conversation already has another open AI ticket.") from exc
    ticket.refresh_from_db()
    return ticket


# --- AI agent tickets (Task 5.09, internal sink) --------------------------------


def create_agent_ticket(conversation, *, category, priority, summary, correlation_id):
    """The real sink for the agent's `create_support_ticket`; return (ticket, created).

    At most one open AI ticket per conversation: an existing one is returned
    unchanged (and never counts against the cap). A new one is refused with
    DomainRateLimitError once the organisation has created
    `settings.AGENT_TICKET_HOURLY_CAP` AI tickets in the last hour (a soft cap:
    simultaneous requests may overshoot it by a few). The audit event holds the
    ticket number, source, category, priority and correlation id, never the summary.
    """
    open_ticket = SupportTicket.objects.filter(
        conversation=conversation, source="ai", status__in=OPEN_STATUSES
    ).first()
    if open_ticket is not None:
        return open_ticket, False
    recent = SupportTicket.objects.filter(
        organisation_id=conversation.organisation_id,
        source="ai",
        created_at__gte=timezone.now() - timedelta(hours=1),
    ).count()
    if recent >= settings.AGENT_TICKET_HOURLY_CAP:
        raise DomainRateLimitError("The hourly AI ticket limit for this organisation is reached.")
    with transaction.atomic():
        ticket, created = create_ai_ticket_if_none_open(
            conversation=conversation, summary=summary, category=category, priority=priority
        )
        if created:
            record_domain_event(
                event_type="ticket.created",
                entity_type="ticket",
                entity_ref=str(ticket.public_id),
                organisation_id=ticket.organisation_id,
                actor_type="agent",
                redacted_payload={
                    "ticket_number": ticket.ticket_number,
                    "source": "ai",
                    "category": category,
                    "priority": priority,
                    "correlation_id": correlation_id,
                },
            )
    return ticket, created
