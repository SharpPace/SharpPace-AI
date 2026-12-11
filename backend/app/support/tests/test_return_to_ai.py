"""Task 9.04 — return_to_ai and handover robustness tests (Phase 9).

Written before the implementation (RED first). Source: phase_9_conversation_and_human_support_revised.md,
Task 9.04: "autonomous AI execution is locked out until a staff member
explicitly invokes return_to_ai (which resets ai_paused=False and logs an audit event)".

Decisions these tests encode:

- RA1: `return_to_ai` needs an explicit active-member actor of the same
  organisation; note at most 500 characters.
- RA2: allowed only from escalated or human_active (else a conflict). It resets
  ai_paused, handling_mode and the assignee, resolves the active escalation
  (default note "Returned to AI") and expires its pending approvals, so nothing
  is left active while the AI is live. Other conversations are untouched.
- RA3: it writes a `conversation.returned_to_ai` audit event (ids and statuses only).
- RA4: it is atomic: if resolving the escalation fails, the conversation stays
  with staff.
- RA5: `open_escalation` never leaves the AI live during an active escalation:
  if an active escalation exists but the conversation is open_ai, it is
  escalated again.
"""

import hashlib
from datetime import timedelta

import pytest
from django.apps import apps
from django.utils import timezone

from conversations.services import ai_gate
from core.exceptions import DomainConflictError, DomainValidationError
from core.tests.factories import make_conversation, make_membership, make_org
from support import workflows
from support.models import ApprovalRequest, HumanEscalation
from support.workflows import open_escalation, return_to_ai


def _conversation(status="escalated", org=None, **extra):
    fields = {"status": status}
    if status in ("escalated", "human_active"):
        fields |= {"ai_paused": True, "handling_mode": "human_only"}
    if status in ("resolved", "closed"):
        fields |= {"resolution_signal": "staff_resolved", "resolved_at": timezone.now()}
    return make_conversation(org or make_org(), **(fields | extra))


def _fresh(obj):
    return type(obj).objects.get(pk=obj.pk)


def _events(event_type):
    model = apps.get_model("audit", "DomainAuditEvent")
    return list(model.objects.filter(event_type=event_type))


def _escalation(conversation):
    return HumanEscalation.objects.create(
        organisation=conversation.organisation, conversation=conversation, reason="uncertain"
    )


def _approval(escalation):
    return ApprovalRequest.objects.create(
        organisation=escalation.organisation,
        conversation=escalation.conversation,
        escalation=escalation,
        tool_name="issue_refund",
        operation_summary="Refund order 1",
        args_sha256=hashlib.sha256(b"a").hexdigest(),
        expires_at=timezone.now() + timedelta(days=1),
    )


@pytest.mark.django_db
@pytest.mark.parametrize("status", ["escalated", "human_active"])
def test_return_to_ai_resets_the_handover_and_resolves_the_escalation(status):
    org = make_org()
    staff = make_membership(org)
    conversation = _conversation(status, org, assigned_to=staff)
    escalation = _escalation(conversation)
    approval = _approval(escalation)
    assert ai_gate(conversation).ai_allowed is False
    return_to_ai(conversation, actor=staff)
    conversation = _fresh(conversation)
    assert conversation.status == "open_ai"
    assert conversation.ai_paused is False
    assert conversation.handling_mode == "ai_only"
    assert conversation.assigned_to is None
    assert ai_gate(conversation).ai_allowed is True
    escalation = _fresh(escalation)
    assert escalation.status == "resolved"
    assert escalation.history[-1]["note"] == "Returned to AI"
    assert escalation.history[-1]["by"] == str(staff.public_id)
    assert _fresh(approval).status == "expired"


@pytest.mark.django_db
def test_custom_note_is_kept_in_the_escalation_history():
    staff_org = make_org()
    staff = make_membership(staff_org)
    conversation = _conversation("human_active", staff_org)
    escalation = _escalation(conversation)
    return_to_ai(conversation, actor=staff, note="Sorted, AI can continue")
    assert _fresh(escalation).history[-1]["note"] == "Sorted, AI can continue"


@pytest.mark.django_db
def test_return_to_ai_without_an_active_escalation_still_works():
    org = make_org()
    staff = make_membership(org)
    conversation = _conversation("human_active", org)
    return_to_ai(conversation, actor=staff)
    assert _fresh(conversation).status == "open_ai"


@pytest.mark.django_db
def test_return_to_ai_leaves_other_conversations_alone():
    org = make_org()
    staff = make_membership(org)
    mine = _conversation("escalated", org)
    theirs = _conversation("escalated", org)
    their_escalation = _escalation(theirs)
    _escalation(mine)
    return_to_ai(mine, actor=staff)
    assert _fresh(theirs).status == "escalated"
    assert _fresh(their_escalation).status == "open"


@pytest.mark.django_db
@pytest.mark.parametrize("status", ["open_ai", "resolved", "closed"])
def test_return_to_ai_outside_a_staff_conversation_is_a_conflict(status):
    org = make_org()
    staff = make_membership(org)
    conversation = _conversation(status, org)
    before = type(conversation).objects.values().get(pk=conversation.pk)
    with pytest.raises(DomainConflictError):
        return_to_ai(conversation, actor=staff)
    assert type(conversation).objects.values().get(pk=conversation.pk) == before
    assert _events("conversation.returned_to_ai") == []


@pytest.mark.django_db
def test_return_to_ai_decides_on_the_database_state():
    org = make_org()
    staff = make_membership(org)
    conversation = _conversation("escalated", org)
    stale = _fresh(conversation)
    return_to_ai(conversation, actor=staff)
    with pytest.raises(DomainConflictError):
        return_to_ai(stale, actor=staff)


@pytest.mark.django_db
def test_return_to_ai_needs_an_explicit_member_of_the_same_organisation():
    org = make_org()
    conversation = _conversation("escalated", org)
    with pytest.raises(DomainValidationError):
        return_to_ai(conversation, actor=None)
    with pytest.raises(DomainValidationError):
        return_to_ai(conversation, actor=make_membership(make_org(), "foreign@example.com"))
    staff = make_membership(org)
    type(staff).objects.filter(pk=staff.pk).update(status="suspended")
    with pytest.raises(DomainValidationError):
        return_to_ai(conversation, actor=_fresh(staff))
    assert _fresh(conversation).status == "escalated"


@pytest.mark.django_db
def test_return_to_ai_note_is_bounded():
    org = make_org()
    staff = make_membership(org)
    conversation = _conversation("escalated", org)
    with pytest.raises(DomainValidationError):
        return_to_ai(conversation, actor=staff, note="a" * 501)
    assert _fresh(conversation).status == "escalated"


@pytest.mark.django_db
def test_return_to_ai_audit_event():
    org = make_org()
    staff = make_membership(org)
    conversation = _conversation("human_active", org)
    return_to_ai(conversation, actor=staff, note="private detail 4242")
    [event] = _events("conversation.returned_to_ai")
    assert event.entity_ref == str(conversation.public_id)
    assert event.organisation_id == org.pk
    assert event.actor_membership_id == staff.pk
    assert event.redacted_payload == {"from": "human_active"}
    assert "4242" not in str(event.redacted_payload)


@pytest.mark.django_db
def test_return_to_ai_is_atomic_when_resolving_the_escalation_fails(monkeypatch):
    org = make_org()
    staff = make_membership(org)
    conversation = _conversation("human_active", org)
    escalation = _escalation(conversation)

    def boom(*args, **kwargs):
        raise RuntimeError("resolve failed")

    monkeypatch.setattr(workflows, "resolve_escalation", boom)
    with pytest.raises(RuntimeError):
        return_to_ai(conversation, actor=staff)
    conversation = _fresh(conversation)
    assert conversation.status == "human_active"
    assert conversation.ai_paused is True
    assert _fresh(escalation).status == "open"
    assert _events("conversation.returned_to_ai") == []


@pytest.mark.django_db
def test_full_handover_cycle_blocks_then_restores_the_ai():
    conversation = make_conversation(make_org())
    org_staff = make_membership(conversation.organisation)
    assert ai_gate(conversation).ai_allowed is True
    open_escalation(conversation, trigger="customer_request")
    assert ai_gate(conversation).ai_allowed is False
    return_to_ai(conversation, actor=org_staff)
    assert ai_gate(conversation).ai_allowed is True
    escalation, created = open_escalation(conversation, trigger="uncertain")
    assert created is True
    assert ai_gate(conversation).ai_allowed is False


# =========================== open_escalation robustness =======================


@pytest.mark.django_db
def test_open_escalation_re_escalates_a_conversation_that_is_live_during_an_active_escalation():
    conversation = _conversation("escalated")
    escalation = _escalation(conversation)
    # An inconsistent state: someone moved the conversation back by hand.
    type(conversation).objects.filter(pk=conversation.pk).update(
        status="open_ai", ai_paused=False, handling_mode="ai_only"
    )
    again, created = open_escalation(conversation, trigger="customer_request")
    assert (again.pk, created) == (escalation.pk, False)
    conversation = _fresh(conversation)
    assert conversation.status == "escalated"
    assert conversation.ai_paused is True
    assert ai_gate(conversation).ai_allowed is False


@pytest.mark.django_db
@pytest.mark.parametrize("status", ["resolved", "closed"])
def test_open_escalation_reopens_a_finished_conversation_with_an_active_escalation(status):
    conversation = _conversation(status)
    escalation = _escalation(conversation)
    again, created = open_escalation(conversation, trigger="customer_request")
    assert (again.pk, created) == (escalation.pk, False)
    assert _fresh(conversation).status == "escalated"
