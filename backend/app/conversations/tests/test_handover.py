"""Task 9.04 — agent handover gate and staff replies (Phase 9).

Written before the implementation (RED first). Source: phase_9_conversation_and_human_support_revised.md,
Task 9.04 and Task 9.02 step 4; PRD 10.

Decisions these tests encode:

- HG1: `ai_gate` decides in Django, deterministically, from the database row
  (never the caller's copy, never a prompt). The AI may respond only when the
  status is open_ai and ai_paused is False. Otherwise the reason is one of
  escalated, human_active, ai_paused, resolved, closed.
- HG2: `staff_reply` always stores sender_type "staff" with the actor's
  membership (no way to pass another sender). It is allowed only on an escalated
  or human_active conversation (anything else is a conflict: escalate or reopen
  first). From escalated it claims the conversation as human_active (keeping an
  existing assignee, else assigning the replier) and keeps the AI locked out.
- HG3: the actor must be an active member of the conversation's organisation;
  content must be non-blank and at most 10,000 characters. Invalid input changes
  nothing.
- HG4: a repeated idempotency key returns the original reply (created=False)
  without a second message or a second transition.
"""

import pytest
from django.apps import apps
from django.utils import timezone

from conversations.models import Conversation, Message
from conversations.services import ai_gate, staff_reply
from conversations.tests.helpers import make_conversation, make_membership, make_org
from core.exceptions import DomainConflictError, DomainValidationError

CASES = [
    ("open_ai", False, True, ""),
    ("open_ai", True, False, "ai_paused"),
    ("escalated", True, False, "escalated"),
    ("human_active", True, False, "human_active"),
    ("resolved", False, False, "resolved"),
    ("closed", False, False, "closed"),
]


def _in(status, org=None, **extra):
    fields = {"status": status}
    if status in ("escalated", "human_active"):
        fields |= {"ai_paused": True, "handling_mode": "human_only"}
    if status in ("resolved", "closed"):
        fields |= {"resolution_signal": "staff_resolved", "resolved_at": timezone.now()}
    return make_conversation(org, **(fields | extra))


def _events(event_type):
    model = apps.get_model("audit", "DomainAuditEvent")
    return list(model.objects.filter(event_type=event_type))


# =========================== ai_gate ==========================================


@pytest.mark.django_db
@pytest.mark.parametrize("status,paused,allowed,reason", CASES)
def test_ai_gate_decisions(status, paused, allowed, reason):
    conversation = _in(status)
    if status == "open_ai":
        Conversation.objects.filter(pk=conversation.pk).update(ai_paused=paused)
    gate = ai_gate(conversation)
    assert gate.ai_allowed is allowed
    assert gate.reason == reason


@pytest.mark.django_db
def test_ai_gate_reads_the_database_not_the_callers_copy():
    conversation = _in("open_ai")
    stale = Conversation.objects.get(pk=conversation.pk)
    Conversation.objects.filter(pk=conversation.pk).update(
        status="escalated", ai_paused=True, handling_mode="human_only"
    )
    assert stale.status == "open_ai"
    gate = ai_gate(stale)
    assert (gate.ai_allowed, gate.reason) == (False, "escalated")


@pytest.mark.django_db
def test_ai_gate_can_lock_the_row_inside_a_transaction():
    from django.db import transaction

    conversation = _in("open_ai")
    with transaction.atomic():
        assert ai_gate(conversation, lock=True).ai_allowed is True


@pytest.mark.django_db
def test_ai_gate_result_is_immutable():
    gate = ai_gate(_in("open_ai"))
    with pytest.raises(AttributeError):
        gate.ai_allowed = False


@pytest.mark.django_db
def test_gate_closes_as_soon_as_the_conversation_is_escalated():
    from conversations.services import escalate_conversation

    conversation = _in("open_ai")
    assert ai_gate(conversation).ai_allowed is True
    escalate_conversation(conversation)
    assert ai_gate(conversation).ai_allowed is False


# =========================== staff_reply ======================================


@pytest.mark.django_db
def test_reply_on_escalated_claims_the_conversation_for_the_replier():
    org = make_org()
    staff = make_membership(org)
    conversation = _in("escalated", org)
    message, created = staff_reply(conversation, actor=staff, content="Hi, I can help.")
    assert created is True
    assert message.sender_type == "staff"
    assert message.sender_membership == staff
    assert message.sequence_number == 1
    conversation.refresh_from_db()
    assert conversation.status == "human_active"
    assert conversation.assigned_to == staff
    assert conversation.ai_paused is True
    assert conversation.handling_mode == "human_only"
    assert conversation.last_message_at is not None
    assert ai_gate(conversation).ai_allowed is False


@pytest.mark.django_db
def test_reply_on_human_active_keeps_the_existing_assignee():
    org = make_org()
    owner = make_membership(org, "owner@example.com")
    other = make_membership(org, "other@example.com")
    conversation = _in("human_active", org, assigned_to=owner)
    message, _ = staff_reply(conversation, actor=other, content="Chiming in.")
    conversation.refresh_from_db()
    assert conversation.assigned_to == owner
    assert message.sender_membership == other


@pytest.mark.django_db
def test_escalated_with_existing_assignee_keeps_it_on_claim():
    org = make_org()
    owner = make_membership(org, "owner@example.com")
    other = make_membership(org, "other@example.com")
    conversation = _in("escalated", org, assigned_to=owner)
    staff_reply(conversation, actor=other, content="Taking a look.")
    conversation.refresh_from_db()
    assert conversation.assigned_to == owner


@pytest.mark.django_db
@pytest.mark.parametrize("status", ["open_ai", "resolved", "closed"])
def test_reply_outside_a_staff_conversation_is_a_conflict(status):
    org = make_org()
    staff = make_membership(org)
    conversation = _in(status, org)
    before = Conversation.objects.values().get(pk=conversation.pk)
    with pytest.raises(DomainConflictError):
        staff_reply(conversation, actor=staff, content="Hello")
    assert Message.objects.filter(conversation=conversation).count() == 0
    assert Conversation.objects.values().get(pk=conversation.pk) == before


@pytest.mark.django_db
def test_decision_uses_the_database_state_not_the_callers_copy():
    org = make_org()
    staff = make_membership(org)
    conversation = _in("escalated", org)
    stale = Conversation.objects.get(pk=conversation.pk)
    Conversation.objects.filter(pk=conversation.pk).update(
        status="open_ai", ai_paused=False, handling_mode="ai_only"
    )
    with pytest.raises(DomainConflictError):
        staff_reply(stale, actor=staff, content="Hello")


@pytest.mark.django_db
def test_actor_is_required_and_must_belong_to_the_organisation():
    conversation = _in("escalated")
    with pytest.raises(DomainValidationError):
        staff_reply(conversation, actor=None, content="Hello")
    foreign = make_membership(make_org(name="Other", slug="other"), "foreign@example.com")
    with pytest.raises(DomainValidationError):
        staff_reply(conversation, actor=foreign, content="Hello")
    conversation.refresh_from_db()
    assert conversation.status == "escalated"
    assert Message.objects.count() == 0


@pytest.mark.django_db
@pytest.mark.parametrize("status", ["suspended", "revoked", "expired"])
def test_inactive_member_cannot_reply(status):
    org = make_org()
    staff = make_membership(org)
    type(staff).objects.filter(pk=staff.pk).update(status=status)
    conversation = _in("escalated", org)
    with pytest.raises(DomainValidationError):
        staff_reply(conversation, actor=type(staff).objects.get(pk=staff.pk), content="Hello")
    assert Message.objects.count() == 0
    assert Conversation.objects.get(pk=conversation.pk).status == "escalated"


@pytest.mark.django_db
@pytest.mark.parametrize("content", ["", "   ", "\n\t", None, "a" * 10_001])
def test_blank_or_oversized_content_is_refused_and_changes_nothing(content):
    org = make_org()
    staff = make_membership(org)
    conversation = _in("escalated", org)
    with pytest.raises(DomainValidationError):
        staff_reply(conversation, actor=staff, content=content)
    assert Message.objects.count() == 0
    assert Conversation.objects.get(pk=conversation.pk).status == "escalated"


@pytest.mark.django_db
def test_reply_at_the_length_limit_is_accepted():
    org = make_org()
    message, _ = staff_reply(
        _in("escalated", org), actor=make_membership(org), content="a" * 10_000
    )
    assert len(message.content) == 10_000


@pytest.mark.django_db
def test_repeated_idempotency_key_returns_the_original_reply():
    org = make_org()
    staff = make_membership(org)
    conversation = _in("escalated", org)
    first, created_first = staff_reply(
        conversation, actor=staff, content="One", idempotency_key="k-1"
    )
    again, created_again = staff_reply(
        conversation, actor=staff, content="One", idempotency_key="k-1"
    )
    assert (created_first, created_again) == (True, False)
    assert again.pk == first.pk
    assert Message.objects.filter(conversation=conversation).count() == 1
    assert len(_events("conversation.status_changed")) == 1


@pytest.mark.django_db
def test_retry_after_the_conversation_moved_on_still_returns_the_original():
    org = make_org()
    staff = make_membership(org)
    conversation = _in("escalated", org)
    first, _ = staff_reply(conversation, actor=staff, content="One", idempotency_key="k-1")
    Conversation.objects.filter(pk=conversation.pk).update(
        status="resolved", resolution_signal="staff_resolved", resolved_at=timezone.now()
    )
    again, created = staff_reply(conversation, actor=staff, content="One", idempotency_key="k-1")
    assert (again.pk, created) == (first.pk, False)


@pytest.mark.django_db
def test_claim_is_audited_with_the_staff_actor():
    org = make_org()
    staff = make_membership(org)
    staff_reply(_in("escalated", org), actor=staff, content="Hello")
    [event] = _events("conversation.status_changed")
    assert event.actor_membership_id == staff.pk
    assert event.redacted_payload["from"] == "escalated"
    assert event.redacted_payload["to"] == "human_active"
    assert "Hello" not in str(event.redacted_payload)


@pytest.mark.django_db
def test_staff_reply_has_no_way_to_spoof_another_sender():
    import inspect

    assert "sender_type" not in inspect.signature(staff_reply).parameters
    org = make_org()
    with pytest.raises(TypeError):
        staff_reply(
            _in("escalated", org),
            actor=make_membership(org),
            content="x",
            sender_type="agent",
        )
