"""Task 9.01 — escalation / approval / conversation / ticket sync tests (Phase 9).

Written before the implementation (RED first). Source: phase_9_conversation_and_human_support_revised.md,
Task 9.01: "Synchronise Conversation, HumanEscalation, ApprovalRequest, and
SupportTicket states so resolving an escalation cleanly updates conversation
status without leaving conversations permanently stuck."

Sync rules these tests encode (owner to confirm):

- SY1: `resolve_escalation` marks an active escalation resolved (stamps
  `resolved_at`, appends a history entry), expires its pending approvals, and
  resolves the conversation with signal `staff_resolved` when the conversation is
  escalated or human_active. A conversation that is already open_ai (returned to
  the AI), resolved or closed is left alone.
- SY2: decided approvals, other escalations' approvals and linked tickets are
  never touched (a ticket may still need human follow-up after resolution).
- SY3: `reopen_escalation` marks a resolved escalation `reopened`, clears
  `resolved_at`, appends history, and routes the conversation to staff:
  resolved or closed -> human_active, open_ai -> escalated; already escalated or
  human_active is left alone.
- SY4: resolving a non-active, or reopening a non-resolved, escalation is a
  DomainConflictError; reopening while another escalation is active for the
  conversation is a DomainConflictError. Nothing changes on any failure.
- SY5: an actor from another organisation is refused; notes are at most 500 chars.
- SY6: the whole operation is atomic: if the conversation step fails, the
  escalation and approvals are unchanged.
- SY7: each operation writes an `escalation.resolved` / `escalation.reopened`
  audit event with statuses only (never the note).
"""

import hashlib
from datetime import timedelta

import pytest
from django.apps import apps
from django.utils import timezone

from core.exceptions import DomainConflictError, DomainValidationError
from core.tests.factories import make_conversation, make_membership, make_org
from support import workflows
from support.models import ApprovalRequest, HumanEscalation, SupportTicket
from support.workflows import reopen_escalation, resolve_escalation


def _conversation(status="escalated", org=None):
    fields = {"status": status}
    if status in ("escalated", "human_active"):
        fields |= {"ai_paused": True, "handling_mode": "human_only"}
    if status in ("resolved", "closed"):
        fields |= {"resolution_signal": "staff_resolved", "resolved_at": timezone.now()}
    return make_conversation(org or make_org(), **fields)


def _escalation(conversation, **extra):
    extra.setdefault("reason", "uncertain")
    return HumanEscalation.objects.create(
        organisation=conversation.organisation, conversation=conversation, **extra
    )


def _approval(escalation, tool="issue_refund", **extra):
    return ApprovalRequest.objects.create(
        organisation=escalation.organisation,
        conversation=escalation.conversation,
        escalation=escalation,
        tool_name=tool,
        operation_summary="Refund order 1",
        args_sha256=hashlib.sha256(tool.encode()).hexdigest(),
        expires_at=timezone.now() + timedelta(days=1),
        **extra,
    )


def _staff(escalation, email=None):
    return make_membership(escalation.organisation, email)


def _fresh(obj):
    return type(obj).objects.get(pk=obj.pk)


def _events(event_type):
    model = apps.get_model("audit", "DomainAuditEvent")
    return list(model.objects.filter(event_type=event_type))


# =========================== resolve_escalation ===============================


@pytest.mark.django_db
@pytest.mark.parametrize("status", ["escalated", "human_active"])
def test_resolve_resolves_escalation_and_conversation(status):
    conversation = _conversation(status)
    escalation = _escalation(conversation)
    staff = _staff(escalation)
    resolve_escalation(escalation, actor=staff, note="Sorted by phone")
    escalation = _fresh(escalation)
    assert escalation.status == "resolved"
    assert escalation.resolved_at is not None
    conversation = _fresh(conversation)
    assert conversation.status == "resolved"
    assert conversation.resolution_signal == "staff_resolved"
    assert conversation.resolved_at is not None


@pytest.mark.django_db
def test_resolve_appends_a_history_entry():
    escalation = _escalation(_conversation())
    staff = _staff(escalation)
    resolve_escalation(escalation, actor=staff, note="Sorted by phone")
    [entry] = _fresh(escalation).history
    assert entry["from"] == "open"
    assert entry["to"] == "resolved"
    assert entry["by"] == str(staff.public_id)
    assert entry["note"] == "Sorted by phone"
    assert entry["at"]


@pytest.mark.django_db
def test_resolve_expires_only_this_escalations_pending_approvals():
    conversation = _conversation()
    escalation = _escalation(conversation)
    staff = _staff(escalation)
    pending = _approval(escalation, "issue_refund")
    decided = _approval(
        escalation,
        "cancel_order",
        status="approved",
        decided_by=staff,
        decided_at=timezone.now(),
    )
    other_conversation = _conversation(org=conversation.organisation)
    other = _approval(_escalation(other_conversation), "issue_refund")
    resolve_escalation(escalation, actor=staff)
    assert _fresh(pending).status == "expired"
    assert _fresh(pending).decided_by is None
    assert _fresh(decided).status == "approved"
    assert _fresh(other).status == "pending"


@pytest.mark.django_db
def test_resolve_leaves_the_linked_ticket_alone():
    conversation = _conversation()
    ticket = SupportTicket.objects.create(
        organisation=conversation.organisation,
        customer=conversation.customer,
        conversation=conversation,
        ticket_number=1,
        summary="Late parcel",
    )
    escalation = _escalation(conversation, ticket=ticket)
    resolve_escalation(escalation, actor=_staff(escalation))
    ticket = _fresh(ticket)
    assert ticket.status == "open"
    assert ticket.resolved_at is None


@pytest.mark.django_db
@pytest.mark.parametrize("status", ["open_ai", "resolved", "closed"])
def test_resolve_leaves_a_conversation_that_is_not_waiting_for_staff(status):
    conversation = _conversation(status)
    before = _fresh(conversation)
    escalation = _escalation(conversation)
    resolve_escalation(escalation, actor=_staff(escalation))
    assert _fresh(escalation).status == "resolved"
    after = _fresh(conversation)
    assert (after.status, after.resolution_signal, after.resolved_at) == (
        before.status,
        before.resolution_signal,
        before.resolved_at,
    )


@pytest.mark.django_db
def test_resolve_a_non_active_escalation_is_a_conflict():
    conversation = _conversation()
    escalation = _escalation(conversation, status="resolved", resolved_at=timezone.now())
    with pytest.raises(DomainConflictError):
        resolve_escalation(escalation, actor=_staff(escalation))
    assert _fresh(conversation).status == "escalated"


@pytest.mark.django_db
def test_resolve_decision_uses_the_database_row_not_the_callers_copy():
    escalation = _escalation(_conversation())
    stale = _fresh(escalation)
    resolve_escalation(escalation, actor=_staff(escalation))
    with pytest.raises(DomainConflictError):
        resolve_escalation(stale, actor=_staff(escalation, "second@example.com"))


@pytest.mark.django_db
def test_resolve_without_an_actor_is_a_system_action():
    escalation = _escalation(_conversation())
    resolve_escalation(escalation)
    [entry] = _fresh(escalation).history
    assert entry["by"] is None
    [event] = _events("escalation.resolved")
    assert event.actor_type == "system"


@pytest.mark.django_db
def test_resolve_refuses_an_actor_from_another_organisation():
    conversation = _conversation()
    escalation = _escalation(conversation)
    foreign = make_membership(make_org(), "foreign@example.com")
    with pytest.raises(DomainValidationError):
        resolve_escalation(escalation, actor=foreign)
    assert _fresh(escalation).status == "open"
    assert _fresh(conversation).status == "escalated"


@pytest.mark.django_db
def test_resolve_note_is_bounded():
    escalation = _escalation(_conversation())
    with pytest.raises(DomainValidationError):
        resolve_escalation(escalation, note="a" * 501)
    resolve_escalation(escalation, note="a" * 500)


@pytest.mark.django_db
def test_resolve_is_atomic_when_the_conversation_step_fails(monkeypatch):
    conversation = _conversation()
    escalation = _escalation(conversation)
    approval = _approval(escalation)

    def boom(*args, **kwargs):
        raise RuntimeError("conversation step failed")

    monkeypatch.setattr(workflows.conversation_services, "resolve_conversation", boom)
    with pytest.raises(RuntimeError):
        resolve_escalation(escalation, actor=_staff(escalation))
    assert _fresh(escalation).status == "open"
    assert _fresh(escalation).history == []
    assert _fresh(approval).status == "pending"
    assert _fresh(conversation).status == "escalated"


@pytest.mark.django_db
def test_resolve_audit_event_has_statuses_only():
    escalation = _escalation(_conversation())
    staff = _staff(escalation)
    resolve_escalation(escalation, actor=staff, note="customer card ending 4242")
    [event] = _events("escalation.resolved")
    assert event.entity_type == "escalation"
    assert event.entity_ref == str(escalation.public_id)
    assert event.organisation_id == escalation.organisation_id
    assert event.actor_membership_id == staff.pk
    assert event.redacted_payload == {"from": "open", "to": "resolved"}
    assert "4242" not in str(event.redacted_payload)


# =========================== reopen_escalation ================================


def _resolved_escalation(conversation):
    escalation = _escalation(conversation)
    resolve_escalation(escalation, actor=_staff(escalation))
    return _fresh(escalation)


@pytest.mark.django_db
@pytest.mark.parametrize("status", ["resolved", "closed"])
def test_reopen_routes_a_finished_conversation_to_staff(status):
    conversation = _conversation()
    escalation = _resolved_escalation(conversation)
    if status == "closed":
        apps.get_model("conversations", "Conversation").objects.filter(pk=conversation.pk).update(
            status="closed"
        )
    reopen_escalation(
        escalation, actor=_staff(escalation, "r@example.com"), note="Customer wrote back"
    )
    escalation = _fresh(escalation)
    assert escalation.status == "reopened"
    assert escalation.resolved_at is None
    conversation = _fresh(conversation)
    assert conversation.status == "human_active"
    assert conversation.ai_paused is True
    assert conversation.resolved_at is None
    assert conversation.resolution_signal == "none"


@pytest.mark.django_db
def test_reopen_escalates_a_conversation_that_went_back_to_the_ai():
    conversation = _conversation()
    escalation = _resolved_escalation(conversation)
    apps.get_model("conversations", "Conversation").objects.filter(pk=conversation.pk).update(
        status="open_ai",
        ai_paused=False,
        handling_mode="ai_only",
        resolution_signal="none",
        resolved_at=None,
    )
    reopen_escalation(escalation)
    conversation = _fresh(conversation)
    assert conversation.status == "escalated"
    assert conversation.ai_paused is True


@pytest.mark.django_db
@pytest.mark.parametrize("status", ["escalated", "human_active"])
def test_reopen_leaves_a_conversation_already_with_staff(status):
    conversation = _conversation()
    escalation = _resolved_escalation(conversation)
    apps.get_model("conversations", "Conversation").objects.filter(pk=conversation.pk).update(
        status=status,
        ai_paused=True,
        handling_mode="human_only",
        resolution_signal="none",
        resolved_at=None,
    )
    reopen_escalation(escalation)
    assert _fresh(conversation).status == status
    assert _fresh(escalation).status == "reopened"


@pytest.mark.django_db
def test_reopen_appends_history_and_keeps_earlier_entries():
    escalation = _resolved_escalation(_conversation())
    first = _fresh(escalation).history
    staff = _staff(escalation, "r@example.com")
    reopen_escalation(escalation, actor=staff, note="again")
    history = _fresh(escalation).history
    assert history[:1] == first
    assert history[-1]["from"] == "resolved"
    assert history[-1]["to"] == "reopened"
    assert history[-1]["by"] == str(staff.public_id)
    assert history[-1]["note"] == "again"


@pytest.mark.django_db
@pytest.mark.parametrize("status", ["open", "in_progress", "reopened"])
def test_reopen_a_non_resolved_escalation_is_a_conflict(status):
    escalation = _escalation(_conversation(), status=status)
    with pytest.raises(DomainConflictError):
        reopen_escalation(escalation)
    assert _fresh(escalation).status == status


@pytest.mark.django_db
def test_reopen_while_another_escalation_is_active_is_a_conflict_and_changes_nothing():
    conversation = _conversation()
    resolved = _resolved_escalation(conversation)
    _escalation(conversation)  # a new active escalation for the same conversation
    before = _fresh(conversation)
    with pytest.raises(DomainConflictError):
        reopen_escalation(resolved)
    assert _fresh(resolved).status == "resolved"
    assert _fresh(conversation).status == before.status


@pytest.mark.django_db
def test_reopen_refuses_an_actor_from_another_organisation():
    escalation = _resolved_escalation(_conversation())
    with pytest.raises(DomainValidationError):
        reopen_escalation(escalation, actor=make_membership(make_org(), "x@example.com"))
    assert _fresh(escalation).status == "resolved"


@pytest.mark.django_db
def test_reopen_audit_event_has_statuses_only():
    escalation = _resolved_escalation(_conversation())
    reopen_escalation(escalation, actor=_staff(escalation, "r@example.com"), note="private note")
    [event] = _events("escalation.reopened")
    assert event.redacted_payload == {"from": "resolved", "to": "reopened"}


# =========================== never stuck ======================================


@pytest.mark.django_db
def test_escalation_cycle_never_leaves_the_conversation_stuck():
    conversation = _conversation()
    escalation = _escalation(conversation)
    resolve_escalation(escalation)
    assert _fresh(conversation).status == "resolved"
    reopen_escalation(escalation)
    assert _fresh(conversation).status == "human_active"
    resolve_escalation(escalation)
    assert _fresh(conversation).status == "resolved"
    assert [e["to"] for e in _fresh(escalation).history] == ["resolved", "reopened", "resolved"]
    # The AI can take the conversation back afterwards.
    from conversations.services import reopen_conversation

    reopen_conversation(_fresh(conversation), to_status="open_ai")
    assert _fresh(conversation).ai_paused is False
