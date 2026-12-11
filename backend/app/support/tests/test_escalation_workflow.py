"""Task 9.03 — human escalation and approval workflow tests (Phase 9).

Written before the implementation (RED first). Source: phase_9_conversation_and_human_support_revised.md,
Task 9.03, PRD 10, Phase 8 Task 8.10.

Decisions these tests encode:

- WF1: each trigger maps to a fixed (reason, priority). A caller may raise the
  priority above the rule but never lower it below it.
- WF2: `open_escalation` is idempotent per conversation: with an active
  escalation it returns it (created=False) and changes nothing. It moves the
  conversation to `escalated`; a resolved or closed conversation is reopened to
  open_ai first. Context is the trigger and `root_execution_id` only, bounded.
- WF3: `assign_escalation` needs an active member of the same organisation;
  open/reopened become `assigned`; an in_progress one stays in_progress.
  `start_escalation` moves assigned to in_progress and claims an escalated
  conversation as human_active for the assignee.
- WF4: `record_approval_request` ensures an approval_required escalation and one
  pending request per (conversation, tool, args digest), expiring in 24 hours;
  repeats return the same request.
- WF5: `decide_approval` needs a member of the same organisation and a pending,
  unexpired request. A late decision marks it expired and is refused. Deciding
  records only; it never changes the escalation, conversation or ticket.
- WF6: every operation writes an audit event with ids and statuses only.
- WF7: invalid input changes nothing (atomic).
"""

import hashlib
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from django.apps import apps
from django.core.exceptions import ValidationError
from django.db import connection
from django.utils import timezone

from core.exceptions import DomainConflictError, DomainValidationError
from core.tests.factories import make_conversation, make_membership, make_org
from support.models import ApprovalRequest, HumanEscalation, SupportTicket
from support.workflows import (
    assign_escalation,
    change_escalation_priority,
    decide_approval,
    expire_stale_approvals,
    open_escalation,
    record_approval_request,
    start_escalation,
)

DIGEST = hashlib.sha256(b"args").hexdigest()

TRIGGERS = {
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


def _conversation(status="open_ai", org=None):
    fields = {"status": status}
    if status in ("escalated", "human_active"):
        fields |= {"ai_paused": True, "handling_mode": "human_only"}
    if status in ("resolved", "closed"):
        fields |= {"resolution_signal": "staff_resolved", "resolved_at": timezone.now()}
    return make_conversation(org or make_org(), **fields)


def _fresh(obj):
    return type(obj).objects.get(pk=obj.pk)


def _events(prefix):
    model = apps.get_model("audit", "DomainAuditEvent")
    return list(model.objects.filter(event_type__startswith=prefix))


def _open(conversation=None, trigger="uncertain", **extra):
    conversation = conversation or _conversation()
    escalation, _ = open_escalation(conversation, trigger=trigger, **extra)
    return escalation


def _staff(escalation_or_conversation, email=None):
    return make_membership(escalation_or_conversation.organisation, email)


# =========================== open_escalation ==================================


@pytest.mark.django_db
@pytest.mark.parametrize("trigger,expected", sorted(TRIGGERS.items()))
def test_trigger_rules(trigger, expected):
    conversation = _conversation()
    escalation, created = open_escalation(
        conversation, trigger=trigger, root_execution_id="exec-123"
    )
    assert created is True
    assert (escalation.reason, escalation.priority) == expected
    assert escalation.status == "open"
    conversation = _fresh(conversation)
    assert (conversation.status, conversation.ai_paused) == ("escalated", True)


@pytest.mark.django_db
def test_context_and_history_are_safe_and_recorded():
    escalation, _ = open_escalation(
        _conversation(), trigger="no_source", root_execution_id="exec-123", note="no policy found"
    )
    assert "no_source" in escalation.context_summary
    assert "exec-123" in escalation.context_summary
    assert "no policy found" in escalation.context_summary
    [entry] = escalation.history
    assert (entry["from"], entry["to"], entry["by"]) == (None, "open", None)


@pytest.mark.django_db
def test_context_is_bounded():
    escalation, _ = open_escalation(_conversation(), trigger="uncertain", note="a" * 5000)
    assert len(escalation.context_summary) <= 2000


@pytest.mark.django_db
@pytest.mark.parametrize("bad", ["bogus", "", None, "UNCERTAIN"])
def test_unknown_trigger_is_refused_and_changes_nothing(bad):
    conversation = _conversation()
    with pytest.raises(DomainValidationError):
        open_escalation(conversation, trigger=bad)
    assert HumanEscalation.objects.count() == 0
    assert _fresh(conversation).status == "open_ai"


@pytest.mark.django_db
@pytest.mark.parametrize("bad", ["has space", "x" * 65, "semi;colon", "a/b"])
def test_malformed_root_execution_id_is_refused(bad):
    conversation = _conversation()
    with pytest.raises(DomainValidationError):
        open_escalation(conversation, trigger="uncertain", root_execution_id=bad)
    assert HumanEscalation.objects.count() == 0
    assert _fresh(conversation).status == "open_ai"


@pytest.mark.django_db
def test_priority_can_be_raised_but_not_lowered_below_the_rule():
    raised, _ = open_escalation(_conversation(), trigger="uncertain", priority="urgent")
    assert raised.priority == "urgent"
    held, _ = open_escalation(_conversation(), trigger="policy_dispute", priority="low")
    assert held.priority == "high"


@pytest.mark.django_db
def test_invalid_priority_is_refused():
    with pytest.raises(DomainValidationError):
        open_escalation(_conversation(), trigger="uncertain", priority="bogus")


@pytest.mark.django_db
def test_open_is_idempotent_while_an_escalation_is_active():
    conversation = _conversation()
    first, created_first = open_escalation(conversation, trigger="uncertain")
    again, created_again = open_escalation(conversation, trigger="customer_request")
    assert (created_first, created_again) == (True, False)
    assert again.pk == first.pk
    assert again.reason == "uncertain"
    assert HumanEscalation.objects.filter(conversation=conversation).count() == 1
    assert len(_events("escalation.created")) == 1


@pytest.mark.django_db
def test_a_new_escalation_is_allowed_after_the_previous_one_resolved():
    conversation = _conversation()
    first = _open(conversation)
    HumanEscalation.objects.filter(pk=first.pk).update(
        status="resolved", resolved_at=timezone.now()
    )
    apps.get_model("conversations", "Conversation").objects.filter(pk=conversation.pk).update(
        status="open_ai", ai_paused=False, handling_mode="ai_only"
    )
    second, created = open_escalation(conversation, trigger="uncertain")
    assert created is True
    assert second.pk != first.pk


@pytest.mark.django_db
@pytest.mark.parametrize("status", ["escalated", "human_active"])
def test_conversation_already_with_staff_keeps_its_status(status):
    conversation = _conversation(status)
    open_escalation(conversation, trigger="uncertain")
    assert _fresh(conversation).status == status


@pytest.mark.django_db
@pytest.mark.parametrize("status", ["resolved", "closed"])
def test_finished_conversation_is_reopened_then_escalated(status):
    conversation = _conversation(status)
    open_escalation(conversation, trigger="customer_request")
    conversation = _fresh(conversation)
    assert conversation.status == "escalated"
    assert conversation.ai_paused is True
    assert conversation.resolved_at is None
    assert conversation.resolution_signal == "none"


@pytest.mark.django_db
def test_ticket_can_be_linked():
    conversation = _conversation()
    ticket = SupportTicket.objects.create(
        organisation=conversation.organisation,
        customer=conversation.customer,
        conversation=conversation,
        ticket_number=1,
        summary="Late parcel",
    )
    escalation, _ = open_escalation(conversation, trigger="uncertain", ticket=ticket)
    assert escalation.ticket == ticket


@pytest.mark.django_db
def test_ticket_from_another_organisation_is_refused_and_changes_nothing():
    conversation = _conversation()
    other = _conversation()
    ticket = SupportTicket.objects.create(
        organisation=other.organisation,
        customer=other.customer,
        conversation=other,
        ticket_number=1,
        summary="x",
    )
    with pytest.raises(ValidationError):
        open_escalation(conversation, trigger="uncertain", ticket=ticket)
    assert HumanEscalation.objects.filter(conversation=conversation).count() == 0
    assert _fresh(conversation).status == "open_ai"


@pytest.mark.django_db
def test_created_audit_event_has_ids_and_statuses_only():
    conversation = _conversation()
    escalation, _ = open_escalation(
        conversation, trigger="policy_dispute", note="customer card ending 4242"
    )
    [event] = _events("escalation.created")
    assert event.entity_ref == str(escalation.public_id)
    assert event.organisation_id == conversation.organisation_id
    assert event.actor_type == "system"
    assert event.redacted_payload == {
        "trigger": "policy_dispute",
        "reason": "sensitive",
        "priority": "high",
    }
    assert "4242" not in str(event.redacted_payload)


@pytest.mark.django_db
def test_staff_can_open_an_escalation_with_an_actor():
    conversation = _conversation()
    staff = _staff(conversation)
    escalation, _ = open_escalation(conversation, trigger="customer_request", actor=staff)
    assert escalation.history[0]["by"] == str(staff.public_id)
    assert _events("escalation.created")[0].actor_membership_id == staff.pk


@pytest.mark.django_db(transaction=True)
def test_concurrent_opens_create_one_escalation():
    conversation = _conversation()

    def go(_):
        try:
            escalation, created = open_escalation(_fresh(conversation), trigger="uncertain")
            return escalation.pk, created
        finally:
            connection.close()

    with ThreadPoolExecutor(max_workers=5) as pool:
        results = list(pool.map(go, range(5)))
    assert len({pk for pk, _ in results}) == 1
    assert sum(1 for _, created in results if created) == 1
    assert HumanEscalation.objects.filter(conversation=conversation).count() == 1


# =========================== assign / start / priority ========================


@pytest.mark.django_db
@pytest.mark.parametrize("status", ["open", "reopened"])
def test_assign_moves_to_assigned(status):
    escalation = _open()
    HumanEscalation.objects.filter(pk=escalation.pk).update(status=status)
    assignee = _staff(escalation)
    manager = _staff(escalation, "manager@example.com")
    assign_escalation(escalation, assignee=assignee, actor=manager, note="yours")
    escalation = _fresh(escalation)
    assert (escalation.status, escalation.assigned_to) == ("assigned", assignee)
    entry = escalation.history[-1]
    assert (entry["to"], entry["by"], entry["note"]) == (
        "assigned",
        str(manager.public_id),
        "yours",
    )
    [event] = _events("escalation.assigned")
    assert event.redacted_payload["assigned_to"] == str(assignee.public_id)


@pytest.mark.django_db
def test_reassign_keeps_in_progress_and_replaces_the_assignee():
    escalation = _open()
    first, second = _staff(escalation), _staff(escalation, "second@example.com")
    assign_escalation(escalation, assignee=first)
    start_escalation(escalation)
    assign_escalation(escalation, assignee=second)
    escalation = _fresh(escalation)
    assert (escalation.status, escalation.assigned_to) == ("in_progress", second)


@pytest.mark.django_db
def test_assign_refuses_a_member_of_another_organisation():
    escalation = _open()
    foreign = make_membership(make_org(), "foreign@example.com")
    with pytest.raises(DomainValidationError):
        assign_escalation(escalation, assignee=foreign)
    assert _fresh(escalation).status == "open"


@pytest.mark.django_db
@pytest.mark.parametrize("status", ["suspended", "revoked", "expired"])
def test_assign_refuses_an_inactive_member(status):
    escalation = _open()
    assignee = _staff(escalation)
    type(assignee).objects.filter(pk=assignee.pk).update(status=status)
    with pytest.raises(DomainValidationError):
        assign_escalation(escalation, assignee=_fresh(assignee))
    assert _fresh(escalation).assigned_to is None


@pytest.mark.django_db
def test_assign_refuses_an_actor_from_another_organisation():
    escalation = _open()
    with pytest.raises(DomainValidationError):
        assign_escalation(
            escalation,
            assignee=_staff(escalation),
            actor=make_membership(make_org(), "foreign@example.com"),
        )


@pytest.mark.django_db
def test_assign_resolved_escalation_is_a_conflict():
    escalation = _open()
    HumanEscalation.objects.filter(pk=escalation.pk).update(
        status="resolved", resolved_at=timezone.now()
    )
    with pytest.raises(DomainConflictError):
        assign_escalation(escalation, assignee=_staff(escalation))


@pytest.mark.django_db
def test_assign_does_not_claim_the_conversation():
    conversation = _conversation()
    escalation = _open(conversation)
    assign_escalation(escalation, assignee=_staff(escalation))
    assert _fresh(conversation).status == "escalated"
    assert _fresh(conversation).assigned_to is None


@pytest.mark.django_db
def test_start_claims_the_conversation_for_the_assignee():
    conversation = _conversation()
    escalation = _open(conversation)
    assignee = _staff(escalation)
    assign_escalation(escalation, assignee=assignee)
    start_escalation(escalation, actor=assignee)
    assert _fresh(escalation).status == "in_progress"
    conversation = _fresh(conversation)
    assert conversation.status == "human_active"
    assert conversation.assigned_to == assignee
    assert conversation.ai_paused is True
    assert _fresh(escalation).history[-1]["to"] == "in_progress"
    assert len(_events("escalation.started")) == 1


@pytest.mark.django_db
def test_start_leaves_a_conversation_already_human_active():
    conversation = _conversation("human_active")
    escalation = _open(conversation)
    assign_escalation(escalation, assignee=_staff(escalation))
    start_escalation(escalation)
    assert _fresh(conversation).status == "human_active"


@pytest.mark.django_db
@pytest.mark.parametrize("status", ["open", "in_progress", "reopened"])
def test_start_needs_an_assigned_escalation(status):
    escalation = _open()
    HumanEscalation.objects.filter(pk=escalation.pk).update(status=status)
    with pytest.raises(DomainConflictError):
        start_escalation(escalation)


@pytest.mark.django_db
def test_change_priority_records_history_and_audit():
    escalation = _open()
    staff = _staff(escalation)
    change_escalation_priority(escalation, priority="urgent", actor=staff)
    escalation = _fresh(escalation)
    assert escalation.priority == "urgent"
    assert escalation.history[-1]["note"] == "priority normal -> urgent"
    [event] = _events("escalation.priority_changed")
    assert event.redacted_payload == {"from": "normal", "to": "urgent"}


@pytest.mark.django_db
def test_change_priority_rejects_bad_values_and_inactive_escalations():
    escalation = _open()
    with pytest.raises(DomainValidationError):
        change_escalation_priority(escalation, priority="bogus")
    HumanEscalation.objects.filter(pk=escalation.pk).update(
        status="resolved", resolved_at=timezone.now()
    )
    with pytest.raises(DomainConflictError):
        change_escalation_priority(escalation, priority="high")


# =========================== record_approval_request ==========================


def _request(conversation, tool="issue_refund", **extra):
    kwargs = {
        "tool_name": tool,
        "operation_summary": "Refund order 123",
        "args_sha256": DIGEST,
        "root_execution_id": "exec-9",
    } | extra
    return record_approval_request(conversation, **kwargs)


@pytest.mark.django_db
def test_approval_request_creates_escalation_and_pending_request():
    conversation = _conversation()
    approval, created = _request(conversation)
    assert created is True
    assert approval.status == "pending"
    assert approval.escalation.reason == "approval_required"
    assert approval.escalation.priority == "high"
    assert approval.root_execution_id == "exec-9"
    assert "exec-9" in approval.escalation.context_summary
    assert _fresh(conversation).status == "escalated"
    delta = approval.expires_at - timezone.now()
    assert timedelta(hours=23) < delta <= timedelta(hours=24)
    [event] = _events("approval.requested")
    assert event.redacted_payload == {"tool_name": "issue_refund"}


@pytest.mark.django_db
def test_approval_request_is_idempotent_for_the_same_action():
    conversation = _conversation()
    first, _ = _request(conversation)
    again, created = _request(conversation)
    assert created is False
    assert again.pk == first.pk
    assert ApprovalRequest.objects.count() == 1
    assert HumanEscalation.objects.count() == 1
    assert len(_events("approval.requested")) == 1


@pytest.mark.django_db
def test_a_different_tool_adds_a_second_request_on_the_same_escalation():
    conversation = _conversation()
    first, _ = _request(conversation, "issue_refund")
    second, created = _request(conversation, "cancel_order")
    assert created is True
    assert second.escalation_id == first.escalation_id
    assert HumanEscalation.objects.count() == 1


@pytest.mark.django_db
def test_approval_request_reuses_an_existing_active_escalation():
    conversation = _conversation()
    existing = _open(conversation, trigger="uncertain")
    approval, _ = _request(conversation)
    assert approval.escalation_id == existing.pk
    assert HumanEscalation.objects.count() == 1


@pytest.mark.django_db
@pytest.mark.parametrize(
    "extra",
    [
        {"tool_name": "Bad Name"},
        {"tool_name": ""},
        {"tool_name": "x" * 65},
        {"args_sha256": "short"},
        {"args_sha256": "G" * 64},
        {"operation_summary": ""},
        {"operation_summary": "a" * 501},
        {"root_execution_id": "has space"},
    ],
)
def test_approval_request_input_is_validated_and_nothing_is_created(extra):
    conversation = _conversation()
    with pytest.raises(DomainValidationError):
        _request(conversation, **extra)
    assert ApprovalRequest.objects.count() == 0
    assert HumanEscalation.objects.count() == 0
    assert _fresh(conversation).status == "open_ai"


@pytest.mark.django_db(transaction=True)
def test_concurrent_identical_requests_create_one_approval():
    conversation = _conversation()

    def go(_):
        try:
            approval, created = _request(_fresh(conversation))
            return approval.pk, created
        finally:
            connection.close()

    with ThreadPoolExecutor(max_workers=5) as pool:
        results = list(pool.map(go, range(5)))
    assert len({pk for pk, _ in results}) == 1
    assert sum(1 for _, created in results if created) == 1


# =========================== decide_approval ==================================


def _pending(conversation=None):
    approval, _ = _request(conversation or _conversation())
    return approval


@pytest.mark.django_db
@pytest.mark.parametrize("decision", ["approved", "rejected"])
def test_decide_records_the_decision(decision):
    approval = _pending()
    staff = _staff(approval)
    decide_approval(approval, decision=decision, actor=staff, notes="checked order")
    approval = _fresh(approval)
    assert approval.status == decision
    assert approval.decided_by == staff
    assert approval.decided_at is not None
    assert approval.decision_notes == "checked order"
    [event] = _events(f"approval.{decision}")
    assert event.actor_membership_id == staff.pk
    assert event.redacted_payload == {
        "tool_name": "issue_refund",
        "from": "pending",
        "to": decision,
    }


@pytest.mark.django_db
@pytest.mark.parametrize("decision", ["approved", "rejected"])
def test_deciding_never_changes_the_escalation_conversation_or_ticket(decision):
    conversation = _conversation()
    ticket = SupportTicket.objects.create(
        organisation=conversation.organisation,
        customer=conversation.customer,
        conversation=conversation,
        ticket_number=1,
        summary="x",
    )
    approval = _pending(conversation)
    before = (
        _fresh(approval.escalation).status,
        _fresh(conversation).status,
        _fresh(ticket).status,
    )
    decide_approval(approval, decision=decision, actor=_staff(approval))
    after = (_fresh(approval.escalation).status, _fresh(conversation).status, _fresh(ticket).status)
    assert before == after


@pytest.mark.django_db
@pytest.mark.parametrize("first", ["approved", "rejected"])
def test_a_decided_request_cannot_be_decided_again(first):
    approval = _pending()
    staff = _staff(approval)
    decide_approval(approval, decision=first, actor=staff)
    with pytest.raises(DomainConflictError):
        decide_approval(approval, decision="approved", actor=staff)
    assert _fresh(approval).status == first


@pytest.mark.django_db
def test_decide_uses_the_database_row_not_the_callers_copy():
    approval = _pending()
    stale = _fresh(approval)
    decide_approval(approval, decision="approved", actor=_staff(approval))
    with pytest.raises(DomainConflictError):
        decide_approval(stale, decision="rejected", actor=_staff(approval, "b@example.com"))


@pytest.mark.django_db
def test_a_late_decision_marks_the_request_expired_and_is_refused():
    approval = _pending()
    ApprovalRequest.objects.filter(pk=approval.pk).update(
        expires_at=timezone.now() - timedelta(minutes=1)
    )
    with pytest.raises(DomainConflictError):
        decide_approval(approval, decision="approved", actor=_staff(approval))
    approval = _fresh(approval)
    assert approval.status == "expired"
    assert approval.decided_by is None


@pytest.mark.django_db
@pytest.mark.parametrize("bad", ["approve", "", None, "pending", "expired"])
def test_decision_must_be_approved_or_rejected(bad):
    approval = _pending()
    with pytest.raises(DomainValidationError):
        decide_approval(approval, decision=bad, actor=_staff(approval))
    assert _fresh(approval).status == "pending"


@pytest.mark.django_db
def test_decide_needs_a_member_of_the_same_organisation():
    approval = _pending()
    with pytest.raises(DomainValidationError):
        decide_approval(approval, decision="approved", actor=None)
    with pytest.raises(DomainValidationError):
        decide_approval(
            approval,
            decision="approved",
            actor=make_membership(make_org(), "foreign@example.com"),
        )
    assert _fresh(approval).status == "pending"


@pytest.mark.django_db
def test_decide_notes_are_bounded():
    approval = _pending()
    with pytest.raises(DomainValidationError):
        decide_approval(approval, decision="approved", actor=_staff(approval), notes="a" * 501)
    assert _fresh(approval).status == "pending"


@pytest.mark.django_db(transaction=True)
def test_concurrent_decisions_have_one_winner():
    approval = _pending()
    staff = _staff(approval)

    def go(decision):
        try:
            decide_approval(_fresh(approval), decision=decision, actor=staff)
            return "won"
        except DomainConflictError:
            return "lost"
        finally:
            connection.close()

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(go, ["approved", "rejected", "approved", "rejected"]))
    assert results.count("won") == 1


# =========================== expire_stale_approvals ===========================


@pytest.mark.django_db
def test_expire_stale_only_touches_overdue_pending_requests():
    conversation = _conversation()
    overdue, _ = _request(conversation, "issue_refund")
    fresh, _ = _request(conversation, "cancel_order")
    staff = _staff(overdue)
    decided, _ = _request(conversation, "update_address")
    decide_approval(decided, decision="approved", actor=staff)
    ApprovalRequest.objects.filter(pk__in=[overdue.pk, decided.pk]).update(
        expires_at=timezone.now() - timedelta(hours=1)
    )
    assert expire_stale_approvals() == 1
    assert _fresh(overdue).status == "expired"
    assert _fresh(fresh).status == "pending"
    assert _fresh(decided).status == "approved"
    assert expire_stale_approvals() == 0
