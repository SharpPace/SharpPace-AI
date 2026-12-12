"""Escalation workflows that keep related state in step (Task 9.01, Phase 9).

Resolving or reopening an escalation also moves its approvals and its
conversation, in one transaction, so a conversation is never left stuck.
Lock order is always conversation first, then escalation, matching message
appends, so these paths cannot deadlock with them.

Conversation changes go through `conversations.services` (a domain app's public
API); this module never touches conversation models.
"""

import re
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from conversations import services as conversation_services
from core.audit import record_domain_event
from core.exceptions import DomainConflictError, DomainValidationError
from support.models import ApprovalRequest, HumanEscalation

ACTIVE_STATUSES = ("open", "assigned", "in_progress", "reopened")
NOTE_MAX_LENGTH = 500
CONTEXT_MAX_LENGTH = 2000
OPERATION_SUMMARY_MAX_LENGTH = 500
APPROVAL_TTL = timedelta(hours=24)
PRIORITY_ORDER = ("low", "normal", "high", "urgent")
_ROOT_EXECUTION_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_TOOL_NAME = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
_ARGS_DIGEST = re.compile(r"^[0-9a-f]{64}$")

# Escalation triggers (PRD 10) mapped to a fixed (reason, priority).
TRIGGER_RULES = {
    "uncertain": ("uncertain", "normal"),
    "no_source": ("uncertain", "normal"),
    "customer_request": ("customer_request", "normal"),
    "policy_dispute": ("sensitive", "high"),
    "sensitive": ("sensitive", "high"),
    "unauthorised_action": ("unauthorised", "high"),
    "approval_required": ("approval_required", "high"),
    "tool_failure": ("failed", "normal"),
    "integration_failure": ("failed", "normal"),
    "budget_exhausted": ("failed", "normal"),
    "safety_rejection": ("sensitive", "high"),
    "failed": ("failed", "normal"),
}


def _check_inputs(escalation, actor, note):
    if len(note or "") > NOTE_MAX_LENGTH:
        raise DomainValidationError(f"A note is at most {NOTE_MAX_LENGTH} characters.")
    if actor is not None and actor.organisation_id != escalation.organisation_id:
        raise DomainValidationError("The actor must belong to the escalation's organisation.")


def _lock(escalation):
    """Lock the conversation, then the escalation; return (conversation, escalation)."""
    conversation_model = type(escalation.conversation)
    conversation = conversation_model.objects.select_for_update().get(pk=escalation.conversation_id)
    locked = HumanEscalation.objects.select_for_update().get(pk=escalation.pk)
    return conversation, locked


def _history_entry(from_status, to_status, actor, note, now):
    return {
        "at": now.isoformat(),
        "from": from_status,
        "to": to_status,
        "by": str(actor.public_id) if actor is not None else None,
        "note": note or "",
    }


def _audit(entity_type, entity, event_type, payload, actor):
    record_domain_event(
        event_type=event_type,
        entity_type=entity_type,
        entity_ref=str(entity.public_id),
        organisation_id=entity.organisation_id,
        actor_type="member" if actor is not None else "system",
        actor_membership_id=getattr(actor, "pk", None),
        actor_user_id=getattr(actor, "user_id", None),
        redacted_payload=payload,
    )


def _record(locked, event_type, from_status, to_status, actor):
    _audit("escalation", locked, event_type, {"from": from_status, "to": to_status}, actor)


@transaction.atomic
def resolve_escalation(escalation, *, actor=None, note=""):
    """Resolve an active escalation; return it.

    Expires its pending approvals and resolves its conversation as
    `staff_resolved` when the conversation is escalated or human_active. A
    conversation already back with the AI, resolved or closed is left alone,
    and so are linked tickets (they may still need human follow-up).
    """
    _check_inputs(escalation, actor, note)
    conversation, locked = _lock(escalation)
    if locked.status not in ACTIVE_STATUSES:
        raise DomainConflictError("Only an active escalation can be resolved.")
    now = timezone.now()
    from_status = locked.status
    locked.history = [*locked.history, _history_entry(from_status, "resolved", actor, note, now)]
    locked.status = "resolved"
    locked.resolved_at = now
    locked.save(update_fields=["status", "resolved_at", "history", "updated_at"])
    ApprovalRequest.objects.filter(escalation=locked, status="pending").update(
        status="expired", updated_at=now
    )
    if conversation.status in ("escalated", "human_active"):
        conversation_services.resolve_conversation(
            conversation, resolution_signal="staff_resolved", actor=actor
        )
    _record(locked, "escalation.resolved", from_status, "resolved", actor)
    escalation.refresh_from_db()
    return escalation


@transaction.atomic
def reopen_escalation(escalation, *, actor=None, note=""):
    """Reopen a resolved escalation and route its conversation back to staff; return it.

    A resolved or closed conversation goes straight to human_active; one that
    went back to the AI is escalated again; one already with staff is left alone.
    """
    _check_inputs(escalation, actor, note)
    conversation, locked = _lock(escalation)
    if locked.status != "resolved":
        raise DomainConflictError("Only a resolved escalation can be reopened.")
    another_active = (
        HumanEscalation.objects.filter(
            organisation_id=locked.organisation_id,
            conversation_id=locked.conversation_id,
            status__in=ACTIVE_STATUSES,
        )
        .exclude(pk=locked.pk)
        .exists()
    )
    if another_active:
        raise DomainConflictError("Another escalation is already active for this conversation.")
    now = timezone.now()
    locked.history = [*locked.history, _history_entry("resolved", "reopened", actor, note, now)]
    locked.status = "reopened"
    locked.resolved_at = None
    locked.save(update_fields=["status", "resolved_at", "history", "updated_at"])
    if conversation.status in ("resolved", "closed"):
        conversation_services.reopen_conversation(
            conversation, to_status="human_active", actor=actor
        )
    elif conversation.status == "open_ai":
        conversation_services.escalate_conversation(conversation, actor=actor)
    _record(locked, "escalation.reopened", "resolved", "reopened", actor)
    escalation.refresh_from_db()
    return escalation


# --- Opening, assigning and progressing escalations (Task 9.03) ---------------


def _validate_root_execution_id(value):
    if value and not _ROOT_EXECUTION_ID.fullmatch(value):
        raise DomainValidationError("root_execution_id is malformed.")


def _ensure_handed_over(locked, actor):
    """Make sure the (locked) conversation is with staff, never live with the AI."""
    if locked.status in ("resolved", "closed"):
        conversation_services.reopen_conversation(locked, to_status="open_ai", actor=actor)
    if locked.status == "open_ai":
        conversation_services.escalate_conversation(locked, actor=actor)


@transaction.atomic
def open_escalation(
    conversation,
    *,
    trigger,
    root_execution_id="",
    priority=None,
    ticket=None,
    note="",
    actor=None,
):
    """Hand a conversation to staff; return (escalation, created).

    Idempotent: with an active escalation it is returned unchanged. Otherwise the
    conversation moves to `escalated` (a resolved or closed one is reopened to
    open_ai first) and an escalation is created with the trigger's reason and
    priority. The caller may raise the priority, never lower it below the rule.
    Context holds the trigger, `root_execution_id` and a bounded note only.
    """
    rule = TRIGGER_RULES.get(trigger) if isinstance(trigger, str) else None
    if rule is None:
        raise DomainValidationError("Unknown escalation trigger.")
    if priority is not None and priority not in PRIORITY_ORDER:
        raise DomainValidationError("Unknown priority.")
    _validate_root_execution_id(root_execution_id)
    if actor is not None and actor.organisation_id != conversation.organisation_id:
        raise DomainValidationError("The actor must belong to the conversation's organisation.")

    locked = type(conversation).objects.select_for_update().get(pk=conversation.pk)
    existing = HumanEscalation.objects.filter(
        organisation_id=locked.organisation_id,
        conversation_id=locked.pk,
        status__in=ACTIVE_STATUSES,
    ).first()
    if existing is not None:
        _ensure_handed_over(locked, actor)
        conversation.refresh_from_db()
        return existing, False

    reason, rule_priority = rule
    if priority is not None and PRIORITY_ORDER.index(priority) > PRIORITY_ORDER.index(
        rule_priority
    ):
        rule_priority = priority
    _ensure_handed_over(locked, actor)

    parts = [f"trigger: {trigger}"]
    if root_execution_id:
        parts.append(f"root_execution_id: {root_execution_id}")
    if note:
        parts.append(f"note: {note}")
    escalation = HumanEscalation.objects.create(
        organisation_id=locked.organisation_id,
        conversation=locked,
        ticket=ticket,
        reason=reason,
        priority=rule_priority,
        context_summary="; ".join(parts)[:CONTEXT_MAX_LENGTH],
        history=[_history_entry(None, "open", actor, "", timezone.now())],
    )
    _audit(
        "escalation",
        escalation,
        "escalation.created",
        {"trigger": trigger, "reason": reason, "priority": rule_priority},
        actor,
    )
    conversation.refresh_from_db()
    return escalation, True


@transaction.atomic
def assign_escalation(escalation, *, assignee, actor=None, note=""):
    """Assign (or reassign) an active escalation to an active member; return it.

    open/reopened become `assigned`; an in_progress escalation stays in_progress.
    The conversation is not claimed here; that happens when work starts.
    """
    _check_inputs(escalation, actor, note)
    if assignee.organisation_id != escalation.organisation_id or assignee.status != "active":
        raise DomainValidationError("The assignee must be an active member of this organisation.")
    _, locked = _lock(escalation)
    if locked.status not in ACTIVE_STATUSES:
        raise DomainConflictError("Only an active escalation can be assigned.")
    from_status = locked.status
    to_status = from_status if from_status == "in_progress" else "assigned"
    now = timezone.now()
    locked.history = [*locked.history, _history_entry(from_status, to_status, actor, note, now)]
    locked.status = to_status
    locked.assigned_to = assignee
    locked.save(update_fields=["status", "assigned_to", "history", "updated_at"])
    _audit(
        "escalation",
        locked,
        "escalation.assigned",
        {"from": from_status, "to": to_status, "assigned_to": str(assignee.public_id)},
        actor,
    )
    escalation.refresh_from_db()
    return escalation


@transaction.atomic
def start_escalation(escalation, *, actor=None, note=""):
    """Start work on an assigned escalation; claim an escalated conversation.

    The conversation becomes human_active for the assignee, so the AI stays
    locked out (Task 9.04). A conversation already human_active is left alone.
    """
    _check_inputs(escalation, actor, note)
    conversation, locked = _lock(escalation)
    if locked.status != "assigned":
        raise DomainConflictError("Only an assigned escalation can be started.")
    now = timezone.now()
    locked.history = [*locked.history, _history_entry("assigned", "in_progress", actor, note, now)]
    locked.status = "in_progress"
    locked.save(update_fields=["status", "history", "updated_at"])
    if conversation.status == "escalated":
        conversation_services.transition_conversation(
            conversation, "human_active", assigned_to=locked.assigned_to, actor=actor
        )
    _record(locked, "escalation.started", "assigned", "in_progress", actor)
    escalation.refresh_from_db()
    return escalation


@transaction.atomic
def change_escalation_priority(escalation, *, priority, actor=None):
    """Change an active escalation's priority; the change is kept in its history."""
    if priority not in PRIORITY_ORDER:
        raise DomainValidationError("Unknown priority.")
    _check_inputs(escalation, actor, "")
    _, locked = _lock(escalation)
    if locked.status not in ACTIVE_STATUSES:
        raise DomainConflictError("Only an active escalation can change priority.")
    old = locked.priority
    if old != priority:
        now = timezone.now()
        entry = _history_entry(
            locked.status, locked.status, actor, f"priority {old} -> {priority}", now
        )
        locked.history = [*locked.history, entry]
        locked.priority = priority
        locked.save(update_fields=["priority", "history", "updated_at"])
        _audit(
            "escalation",
            locked,
            "escalation.priority_changed",
            {"from": old, "to": priority},
            actor,
        )
    escalation.refresh_from_db()
    return escalation


# --- Approval requests (Task 9.03, Phase 8 Task 8.10) --------------------------


@transaction.atomic
def record_approval_request(
    conversation,
    *,
    tool_name,
    operation_summary,
    args_sha256,
    root_execution_id="",
    expires_in=APPROVAL_TTL,
):
    """Record a blocked write tool as a pending approval; return (approval, created).

    Ensures the conversation has an active `approval_required` escalation (an
    existing active one is reused) and one pending request per (conversation,
    tool, args digest). Only the digest of the arguments is stored.
    """
    if not _TOOL_NAME.fullmatch(tool_name or ""):
        raise DomainValidationError("tool_name is malformed.")
    if not _ARGS_DIGEST.fullmatch(args_sha256 or ""):
        raise DomainValidationError("args_sha256 must be 64 lower-case hex characters.")
    if not operation_summary or len(operation_summary) > OPERATION_SUMMARY_MAX_LENGTH:
        raise DomainValidationError("operation_summary must be 1 to 500 characters.")
    _validate_root_execution_id(root_execution_id)

    escalation, _ = open_escalation(
        conversation, trigger="approval_required", root_execution_id=root_execution_id
    )
    existing = ApprovalRequest.objects.filter(
        organisation_id=escalation.organisation_id,
        conversation_id=escalation.conversation_id,
        tool_name=tool_name,
        args_sha256=args_sha256,
        status="pending",
    ).first()
    if existing is not None:
        return existing, False
    approval = ApprovalRequest.objects.create(
        organisation_id=escalation.organisation_id,
        conversation_id=escalation.conversation_id,
        escalation=escalation,
        tool_name=tool_name,
        operation_summary=operation_summary,
        args_sha256=args_sha256,
        root_execution_id=root_execution_id,
        expires_at=timezone.now() + expires_in,
    )
    _audit("approval", approval, "approval.requested", {"tool_name": tool_name}, None)
    return approval, True


def decide_approval(approval, *, decision, actor, notes=""):
    """Approve or reject a pending request; return it.

    This only records the decision. It never runs the tool and never changes the
    escalation, conversation or ticket. A request past its expiry is marked
    expired (and that is kept) and the decision is refused.
    """
    if decision not in ("approved", "rejected"):
        raise DomainValidationError("Decision must be approved or rejected.")
    if actor is None or actor.organisation_id != approval.organisation_id:
        raise DomainValidationError("A member of this organisation must decide.")
    if len(notes or "") > NOTE_MAX_LENGTH:
        raise DomainValidationError(f"Notes are at most {NOTE_MAX_LENGTH} characters.")
    expired = False
    with transaction.atomic():
        locked = ApprovalRequest.objects.select_for_update().get(pk=approval.pk)
        if locked.status != "pending":
            raise DomainConflictError("This request has already been decided or has expired.")
        now = timezone.now()
        if locked.expires_at <= now:
            locked.status = "expired"
            locked.save(update_fields=["status", "updated_at"])
            _audit(
                "approval",
                locked,
                "approval.expired",
                {"tool_name": locked.tool_name, "from": "pending", "to": "expired"},
                None,
            )
            expired = True
        else:
            locked.status = decision
            locked.decided_by = actor
            locked.decided_at = now
            locked.decision_notes = notes or ""
            locked.save(
                update_fields=["status", "decided_by", "decided_at", "decision_notes", "updated_at"]
            )
            _audit(
                "approval",
                locked,
                f"approval.{decision}",
                {"tool_name": locked.tool_name, "from": "pending", "to": decision},
                actor,
            )
    if expired:
        raise DomainConflictError("This approval request has expired.")
    approval.refresh_from_db()
    return approval


def expire_stale_approvals(now=None):
    """Mark every overdue pending request expired; return how many changed."""
    now = now or timezone.now()
    ids = list(
        ApprovalRequest.objects.filter(status="pending", expires_at__lte=now).values_list(
            "pk", flat=True
        )
    )
    count = 0
    for pk in ids:
        with transaction.atomic():
            locked = (
                ApprovalRequest.objects.select_for_update()
                .filter(pk=pk, status="pending", expires_at__lte=now)
                .first()
            )
            if locked is None:
                continue
            locked.status = "expired"
            locked.save(update_fields=["status", "updated_at"])
            _audit(
                "approval",
                locked,
                "approval.expired",
                {"tool_name": locked.tool_name, "from": "pending", "to": "expired"},
                None,
            )
            count += 1
    return count


@transaction.atomic
def resolve_conversation_for_staff(conversation, *, actor):
    """Staff resolves a conversation (signal `staff_resolved`); return it.

    An active escalation is resolved with it (which resolves the conversation);
    otherwise the conversation is resolved directly. Illegal moves are conflicts.
    """
    locked = type(conversation).objects.select_for_update().get(pk=conversation.pk)
    escalation = HumanEscalation.objects.filter(
        organisation_id=locked.organisation_id,
        conversation_id=locked.pk,
        status__in=ACTIVE_STATUSES,
    ).first()
    if escalation is not None and locked.status in ("escalated", "human_active"):
        resolve_escalation(escalation, actor=actor)
    else:
        conversation_services.resolve_conversation(
            locked, resolution_signal="staff_resolved", actor=actor
        )
    conversation.refresh_from_db()
    return conversation


@transaction.atomic
def return_to_ai(conversation, *, actor, note=""):
    """Staff hands an escalated or human-active conversation back to the AI.

    Needs an explicit active member. Resets ai_paused, handling mode and assignee,
    resolves the active escalation (default note "Returned to AI") and expires its
    pending approvals, so nothing stays active while the AI is live. Atomic.
    """
    if actor is None or actor.organisation_id != conversation.organisation_id:
        raise DomainValidationError("A member of this organisation must return a conversation.")
    if actor.status != "active":
        raise DomainValidationError("Only an active member can return a conversation to the AI.")
    if len(note or "") > NOTE_MAX_LENGTH:
        raise DomainValidationError(f"A note is at most {NOTE_MAX_LENGTH} characters.")
    locked = type(conversation).objects.select_for_update().get(pk=conversation.pk)
    from_status = locked.status
    if from_status not in ("escalated", "human_active"):
        raise DomainConflictError("Only an escalated or human-active conversation can be returned.")
    conversation_services.transition_conversation(locked, "open_ai", actor=actor)
    escalation = HumanEscalation.objects.filter(
        organisation_id=locked.organisation_id,
        conversation_id=locked.pk,
        status__in=ACTIVE_STATUSES,
    ).first()
    if escalation is not None:
        resolve_escalation(escalation, actor=actor, note=note or "Returned to AI")
    _audit("conversation", locked, "conversation.returned_to_ai", {"from": from_status}, actor)
    conversation.refresh_from_db()
    return conversation
