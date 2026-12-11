"""Conversation-domain services (Phase 9)."""

import hashlib
from dataclasses import dataclass

from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from conversations.models import MESSAGE_MAX_LENGTH, Conversation, CustomerRecord, Message
from core.audit import record_domain_event
from core.exceptions import DomainConflictError, DomainValidationError


def hash_visitor_token(raw_token):
    """Return the SHA-256 hex digest stored in place of a widget visitor token."""
    if not raw_token:
        raise ValueError("A visitor token is required.")
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _anonymise_queryset(queryset):
    now = timezone.now()
    return queryset.filter(anonymised_at__isnull=True).update(
        display_name="",
        email="",
        external_customer_ref=None,
        visitor_token_hash="",
        anonymised_at=now,
        updated_at=now,
    )


def anonymise_customer(customer):
    """Erase a customer's personal data but keep the row and its history links.

    Returns True when this call changed the record, False when it was already
    anonymised (idempotent; the first timestamp is kept).
    """
    changed = _anonymise_queryset(CustomerRecord.objects.filter(pk=customer.pk)) > 0
    if changed:
        customer.refresh_from_db()
    return changed


def anonymise_organisation_customers(organisation):
    """Anonymise every not-yet-anonymised customer of one organisation (offboarding)."""
    return _anonymise_queryset(CustomerRecord.objects.for_organisation(organisation))


_METADATA_FIELDS = frozenset(
    {
        "sender_membership",
        "delivery_status",
        "correlation_id",
        "root_execution_id",
        "agent_id",
        "agent_version",
        "answer_status",
        "citations",
        "response_latency_ms",
        "ai_execution_status",
    }
)


def append_message(conversation, *, sender_type, content, idempotency_key="", **metadata):
    """Append one message with the next sequence number; return (message, created).

    The conversation row is locked for the whole transaction, so concurrent
    appends are serialised and sequence numbers are unique and gap-free. A
    repeated non-empty idempotency key returns the original message and adds
    nothing.
    """
    unknown = set(metadata) - _METADATA_FIELDS
    if unknown:
        raise TypeError(f"Unknown message fields: {sorted(unknown)}")
    with transaction.atomic():
        locked = Conversation.objects.select_for_update().get(pk=conversation.pk)
        if idempotency_key:
            existing = Message.objects.filter(
                conversation=locked, idempotency_key=idempotency_key
            ).first()
            if existing is not None:
                return existing, False
        last = Message.objects.filter(conversation=locked).aggregate(last=Max("sequence_number"))
        message = Message.objects.create(
            organisation_id=locked.organisation_id,
            conversation=locked,
            sequence_number=(last["last"] or 0) + 1,
            sender_type=sender_type,
            content=content,
            idempotency_key=idempotency_key,
            **metadata,
        )
        now = timezone.now()
        Conversation.objects.filter(pk=locked.pk).update(last_message_at=now, updated_at=now)
    return message, True


# --- Lifecycle state machine (Task 9.01) -------------------------------------

LEGAL_TRANSITIONS = {
    "open_ai": frozenset({"escalated", "resolved", "closed"}),
    "escalated": frozenset({"human_active", "resolved", "open_ai"}),
    "human_active": frozenset({"resolved", "open_ai"}),
    "resolved": frozenset({"closed", "open_ai", "human_active"}),
    "closed": frozenset({"open_ai", "human_active"}),
}
RESOLVING_SIGNALS = frozenset({"customer_confirmed", "staff_resolved", "verified_completion"})
_HUMAN_STATES = frozenset({"escalated", "human_active"})
_REOPENABLE = ("resolved", "closed")
_UNSET = object()


def _apply_resolution(locked, from_status, to_status, resolution_signal):
    """Set the resolution fields for one transition (validated before any write)."""
    if to_status == "resolved":
        if resolution_signal not in RESOLVING_SIGNALS:
            raise DomainValidationError("Resolving needs a valid resolution signal.")
        locked.resolution_signal = resolution_signal
        locked.resolved_at = timezone.now()
    elif to_status == "closed" and from_status == "open_ai":
        if resolution_signal != "inactive_closed":
            raise DomainValidationError("Only an inactive close may skip resolution.")
        locked.resolution_signal = "inactive_closed"
        locked.resolved_at = None
    elif resolution_signal is not None:
        raise DomainValidationError("A resolution signal does not apply to this transition.")
    elif from_status in _REOPENABLE and to_status in ("open_ai", "human_active"):
        locked.resolution_signal = "none"
        locked.resolved_at = None


def _apply_handover(locked, to_status, assigned_to):
    if assigned_to is not _UNSET and to_status not in _HUMAN_STATES:
        raise DomainValidationError("An assignee only applies to escalated or human-active.")
    if to_status in _HUMAN_STATES:
        locked.ai_paused = True
        locked.handling_mode = "human_only"
        if assigned_to is not _UNSET:
            locked.assigned_to = assigned_to
    elif to_status == "open_ai":
        locked.ai_paused = False
        locked.handling_mode = "ai_only"
        locked.assigned_to = None


def transition_conversation(
    conversation,
    to_status,
    *,
    resolution_signal=None,
    assigned_to=_UNSET,
    actor=None,
    allowed_from=None,
):
    """Move a conversation along the lifecycle and return it.

    The decision uses the row locked in this transaction, not the caller's copy,
    so concurrent callers get one winner. Illegal moves raise DomainConflictError;
    bad inputs raise DomainValidationError; nothing is written in either case.
    `actor` is the staff membership responsible (None for system actions).
    """
    if to_status not in Conversation.Status.values:
        raise DomainValidationError("Unknown conversation status.")
    with transaction.atomic():
        locked = Conversation.objects.select_for_update().get(pk=conversation.pk)
        from_status = locked.status
        legal = to_status in LEGAL_TRANSITIONS[from_status]
        if not legal or (allowed_from is not None and from_status not in allowed_from):
            raise DomainConflictError(
                f"Cannot move a conversation from {from_status} to {to_status}."
            )
        _apply_resolution(locked, from_status, to_status, resolution_signal)
        _apply_handover(locked, to_status, assigned_to)
        locked.status = to_status
        locked.save(
            update_fields=[
                "status",
                "ai_paused",
                "handling_mode",
                "assigned_to",
                "resolution_signal",
                "resolved_at",
                "updated_at",
            ]
        )
        record_domain_event(
            event_type="conversation.status_changed",
            entity_type="conversation",
            entity_ref=str(locked.public_id),
            organisation_id=locked.organisation_id,
            actor_type="member" if actor is not None else "system",
            actor_membership_id=getattr(actor, "pk", None),
            actor_user_id=getattr(actor, "user_id", None),
            redacted_payload={
                "from": from_status,
                "to": to_status,
                "resolution_signal": locked.resolution_signal,
            },
        )
    conversation.refresh_from_db()
    return conversation


def escalate_conversation(conversation, *, actor=None):
    return transition_conversation(conversation, "escalated", actor=actor)


def resolve_conversation(conversation, *, resolution_signal, actor=None):
    return transition_conversation(
        conversation, "resolved", resolution_signal=resolution_signal, actor=actor
    )


def close_conversation(conversation, *, inactive=False, actor=None):
    """Close a resolved conversation, or (inactive=True) an open AI one after inactivity."""
    return transition_conversation(
        conversation,
        "closed",
        resolution_signal="inactive_closed" if inactive else None,
        actor=actor,
    )


def reopen_conversation(conversation, *, to_status, actor=None, assigned_to=_UNSET):
    """Reopen a resolved or closed conversation; the caller names the target.

    `to_status` is open_ai (the AI resumes) or human_active (straight to staff).
    """
    if to_status not in ("open_ai", "human_active"):
        raise DomainValidationError("A reopened conversation resumes as open_ai or human_active.")
    return transition_conversation(
        conversation,
        to_status,
        actor=actor,
        assigned_to=assigned_to,
        allowed_from=_REOPENABLE,
    )


def customer_summary(customer):
    """Staff-safe customer identity; blank once the customer is anonymised."""
    if customer is None:
        return None
    anonymised = customer.anonymised_at is not None
    return {
        "customer_id": str(customer.public_id),
        "display_name": "" if anonymised else customer.display_name,
        "email": "" if anonymised else customer.email,
    }


def find_conversation(organisation, public_id):
    """The organisation's conversation with this public id, or None (foreign ids too)."""
    return Conversation.objects.filter(organisation=organisation, public_id=public_id).first()


def find_conversation_in_organisation(organisation_public_id, public_id):
    """A conversation by the public ids of both it and its organisation, or None.

    For signed internal callers that name the organisation by public id. An unknown
    organisation, an unknown conversation and another organisation's conversation
    are all None, so the caller cannot tell them apart.
    """
    return (
        Conversation.objects.filter(
            organisation__public_id=organisation_public_id, public_id=public_id
        )
        .select_related("organisation", "customer")
        .first()
    )


def find_customer(organisation, public_id):
    """The organisation's customer with this public id, or None (foreign ids too)."""
    return CustomerRecord.objects.filter(organisation=organisation, public_id=public_id).first()


def assign_conversation(conversation, *, assignee, actor=None):
    """Assign (or, with None, unassign) an escalated or human-active conversation.

    Never changes status, ai_paused or handling mode. The assignee must be an
    active member of the conversation's organisation. Decided on the locked row.
    """
    organisation_id = conversation.organisation_id
    if actor is not None and actor.organisation_id != organisation_id:
        raise DomainValidationError("The actor must belong to this organisation.")
    if assignee is not None and (
        assignee.organisation_id != organisation_id or assignee.status != "active"
    ):
        raise DomainValidationError("The assignee must be an active member of this organisation.")
    with transaction.atomic():
        locked = Conversation.objects.select_for_update().get(pk=conversation.pk)
        if locked.status not in _HUMAN_STATES:
            raise DomainConflictError(
                "Only an escalated or human-active conversation can be assigned."
            )
        locked.assigned_to = assignee
        locked.save(update_fields=["assigned_to", "updated_at"])
        record_domain_event(
            event_type="conversation.assigned",
            entity_type="conversation",
            entity_ref=str(locked.public_id),
            organisation_id=organisation_id,
            actor_type="member" if actor is not None else "system",
            actor_membership_id=getattr(actor, "pk", None),
            actor_user_id=getattr(actor, "user_id", None),
            redacted_payload={"assigned_to": str(assignee.public_id) if assignee else None},
        )
    conversation.refresh_from_db()
    return conversation


# --- Agent handover (Task 9.04) ----------------------------------------------


@dataclass(frozen=True)
class AiGate:
    """Whether the AI may respond to this conversation, and why not."""

    ai_allowed: bool
    reason: str = ""


def evaluate_ai_gate(status, ai_paused):
    """Pure rule: the AI may respond only to an open_ai conversation that is not paused."""
    if status == "open_ai":
        return AiGate(False, "ai_paused") if ai_paused else AiGate(True)
    return AiGate(False, status)


def ai_gate(conversation, *, lock=False):
    """The hard server-side handover gate (never a prompt, never the caller's copy).

    Reads the current database row. Call it before invoking the Platform Planner
    and again before persisting an AI reply, so a handover that happens while the
    AI is working discards that reply. `lock=True` takes a row lock (inside a
    transaction) so the decision cannot change until the transaction ends.
    """
    queryset = Conversation.objects.only("status", "ai_paused")
    if lock:
        queryset = queryset.select_for_update()
    row = queryset.get(pk=conversation.pk)
    return evaluate_ai_gate(row.status, row.ai_paused)


def staff_reply(conversation, *, actor, content, idempotency_key=""):
    """Post a staff reply; return (message, created).

    The sender is always `staff` with the actor's membership. Allowed only on an
    escalated or human_active conversation. From escalated it claims the
    conversation as human_active (keeping an existing assignee, otherwise
    assigning the replier), so the AI stays locked out. A repeated idempotency
    key returns the original reply.
    """
    if actor is None or actor.organisation_id != conversation.organisation_id:
        raise DomainValidationError("A member of this organisation must reply.")
    if actor.status != "active":
        raise DomainValidationError("Only an active member can reply.")
    if not content or not content.strip() or len(content) > MESSAGE_MAX_LENGTH:
        raise DomainValidationError(f"A reply is 1 to {MESSAGE_MAX_LENGTH} characters.")
    with transaction.atomic():
        locked = Conversation.objects.select_for_update().get(pk=conversation.pk)
        if idempotency_key:
            existing = Message.objects.filter(
                conversation=locked, idempotency_key=idempotency_key
            ).first()
            if existing is not None:
                return existing, False
        if locked.status not in ("escalated", "human_active"):
            raise DomainConflictError(
                "Staff can reply only to an escalated or human-active conversation."
            )
        if locked.status == "escalated":
            transition_conversation(
                locked, "human_active", assigned_to=locked.assigned_to or actor, actor=actor
            )
        message, created = append_message(
            locked,
            sender_type="staff",
            content=content,
            idempotency_key=idempotency_key,
            sender_membership=actor,
        )
    conversation.refresh_from_db()
    return message, created
