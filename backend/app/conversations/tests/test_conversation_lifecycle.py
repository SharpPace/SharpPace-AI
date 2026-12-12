"""Task 9.01 — Conversation lifecycle state machine tests (Phase 9).

Written before the implementation (RED first). Source: phase_9_conversation_and_human_support_revised.md,
Task 9.01, PRD 8.3 and 12.1.

Decisions these tests encode:

- LC1: legal transitions are exactly
  open_ai -> escalated | resolved | closed
  escalated -> human_active | resolved | open_ai
  human_active -> resolved | open_ai
  resolved -> closed | open_ai | human_active
  closed -> open_ai | human_active.
  Every other pair, including same-state, raises DomainConflictError (409) and
  changes nothing. The decision uses the locked database row, not the caller's copy.
- LC2: `resolved` needs a resolving signal (customer_confirmed, staff_resolved,
  verified_completion) else DomainValidationError; it stamps `resolved_at`.
- LC3: `closed` from `resolved` keeps the signal and `resolved_at`; `closed` from
  `open_ai` needs signal `inactive_closed` and leaves `resolved_at` empty
  (inactive_closed is never a resolution).
- LC4: escalated and human_active set ai_paused=True and handling_mode=human_only.
  open_ai sets ai_paused=False, handling_mode=ai_only and clears the assignee.
- LC5: reopening (resolved/closed -> open_ai | human_active) clears the resolution
  signal and `resolved_at`; the caller must name the target explicitly.
- LC6: every successful transition writes one audit event
  (`conversation.status_changed`) with ids and statuses only, never content;
  failed transitions write none and change nothing.
- LC7: an assignee from another organisation is refused and the row is unchanged.
- LC8: an AI message never resolves a conversation.
- LC9: concurrent transitions to the same state give exactly one winner.
"""

from concurrent.futures import ThreadPoolExecutor

import pytest
from django.apps import apps
from django.core.exceptions import ValidationError
from django.db import connection
from django.utils import timezone

from conversations.models import Conversation
from conversations.services import (
    append_message,
    close_conversation,
    escalate_conversation,
    reopen_conversation,
    resolve_conversation,
    transition_conversation,
)
from conversations.tests.helpers import make_conversation, make_membership, make_org
from core.exceptions import DomainConflictError, DomainValidationError

LEGAL = {
    ("open_ai", "escalated"),
    ("open_ai", "resolved"),
    ("open_ai", "closed"),
    ("escalated", "human_active"),
    ("escalated", "resolved"),
    ("escalated", "open_ai"),
    ("human_active", "resolved"),
    ("human_active", "open_ai"),
    ("resolved", "closed"),
    ("resolved", "open_ai"),
    ("resolved", "human_active"),
    ("closed", "open_ai"),
    ("closed", "human_active"),
}
STATUSES = ["open_ai", "escalated", "human_active", "resolved", "closed"]
ILLEGAL = [(a, b) for a in STATUSES for b in STATUSES if (a, b) not in LEGAL]


def _in(status, org=None, **extra):
    """A conversation in `status` with consistent fields."""
    fields = {"status": status}
    if status in ("escalated", "human_active"):
        fields |= {"ai_paused": True, "handling_mode": "human_only"}
    if status in ("resolved", "closed"):
        fields |= {"resolution_signal": "staff_resolved", "resolved_at": timezone.now()}
    return make_conversation(org, **(fields | extra))


def _args(to_status):
    if to_status == "resolved":
        return {"resolution_signal": "staff_resolved"}
    return {}


def _go(conversation, to_status, **extra):
    kwargs = _args(to_status) | extra
    if to_status == "closed" and conversation.status == "open_ai":
        kwargs = {"resolution_signal": "inactive_closed"}
    return transition_conversation(conversation, to_status, **kwargs)


def _events():
    model = apps.get_model("audit", "DomainAuditEvent")
    return list(model.objects.filter(event_type="conversation.status_changed"))


# --- transition table -------------------------------------------------------


@pytest.mark.django_db
@pytest.mark.parametrize("from_status,to_status", sorted(LEGAL))
def test_legal_transitions_succeed(from_status, to_status):
    conversation = _in(from_status)
    result = _go(conversation, to_status)
    assert result.status == to_status
    conversation.refresh_from_db()
    assert conversation.status == to_status


@pytest.mark.django_db
@pytest.mark.parametrize("from_status,to_status", ILLEGAL)
def test_illegal_transitions_raise_conflict_and_change_nothing(from_status, to_status):
    conversation = _in(from_status)
    before = Conversation.objects.values().get(pk=conversation.pk)
    with pytest.raises(DomainConflictError):
        transition_conversation(conversation, to_status, **_args(to_status))
    assert Conversation.objects.values().get(pk=conversation.pk) == before
    assert _events() == []


@pytest.mark.django_db
def test_unknown_target_status_is_a_validation_error():
    with pytest.raises(DomainValidationError):
        transition_conversation(_in("open_ai"), "bogus")


@pytest.mark.django_db
def test_decision_uses_locked_database_row_not_the_callers_copy():
    conversation = _in("open_ai")
    stale = Conversation.objects.get(pk=conversation.pk)
    escalate_conversation(conversation)
    # `stale` still says open_ai; the database says escalated.
    with pytest.raises(DomainConflictError):
        escalate_conversation(stale)


@pytest.mark.django_db
def test_passed_instance_is_updated_in_place():
    conversation = _in("open_ai")
    escalate_conversation(conversation)
    assert conversation.status == "escalated"
    assert conversation.ai_paused is True


# --- resolution rules -------------------------------------------------------


@pytest.mark.django_db
@pytest.mark.parametrize("signal", ["customer_confirmed", "staff_resolved", "verified_completion"])
@pytest.mark.parametrize("from_status", ["open_ai", "escalated", "human_active"])
def test_resolve_with_valid_signal_stamps_resolved_at(from_status, signal):
    conversation = _in(from_status)
    resolve_conversation(conversation, resolution_signal=signal)
    conversation.refresh_from_db()
    assert conversation.status == "resolved"
    assert conversation.resolution_signal == signal
    assert conversation.resolved_at is not None


@pytest.mark.django_db
@pytest.mark.parametrize("signal", [None, "none", "inactive_closed", "bogus", ""])
def test_resolve_without_a_resolving_signal_is_refused(signal):
    conversation = _in("open_ai")
    with pytest.raises(DomainValidationError):
        resolve_conversation(conversation, resolution_signal=signal)
    conversation.refresh_from_db()
    assert conversation.status == "open_ai"
    assert conversation.resolved_at is None


@pytest.mark.django_db
def test_close_after_resolve_keeps_the_resolution():
    conversation = _in("open_ai")
    resolve_conversation(conversation, resolution_signal="customer_confirmed")
    stamp = Conversation.objects.get(pk=conversation.pk).resolved_at
    close_conversation(conversation)
    conversation.refresh_from_db()
    assert conversation.status == "closed"
    assert conversation.resolution_signal == "customer_confirmed"
    assert conversation.resolved_at == stamp


@pytest.mark.django_db
def test_inactive_close_from_open_ai_is_not_a_resolution():
    conversation = _in("open_ai")
    close_conversation(conversation, inactive=True)
    conversation.refresh_from_db()
    assert conversation.status == "closed"
    assert conversation.resolution_signal == "inactive_closed"
    assert conversation.resolved_at is None


@pytest.mark.django_db
def test_close_from_open_ai_without_inactive_flag_is_refused():
    conversation = _in("open_ai")
    with pytest.raises(DomainValidationError):
        close_conversation(conversation)
    conversation.refresh_from_db()
    assert conversation.status == "open_ai"


@pytest.mark.django_db
def test_close_after_resolve_rejects_a_new_signal():
    conversation = _in("resolved")
    with pytest.raises(DomainValidationError):
        transition_conversation(conversation, "closed", resolution_signal="inactive_closed")


@pytest.mark.django_db
def test_ai_message_never_resolves_a_conversation():
    conversation = _in("open_ai")
    append_message(
        conversation,
        sender_type="agent",
        content="Glad that is sorted!",
        answer_status="cited",
        ai_execution_status="succeeded",
    )
    conversation.refresh_from_db()
    assert conversation.status == "open_ai"
    assert conversation.resolved_at is None
    assert conversation.resolution_signal == "none"


# --- side effects of each state ---------------------------------------------


@pytest.mark.django_db
def test_escalate_pauses_the_ai_and_sets_human_only():
    conversation = _in("open_ai")
    escalate_conversation(conversation)
    conversation.refresh_from_db()
    assert (conversation.status, conversation.ai_paused, conversation.handling_mode) == (
        "escalated",
        True,
        "human_only",
    )


@pytest.mark.django_db
def test_claim_by_staff_assigns_and_keeps_ai_paused():
    org = make_org()
    staff = make_membership(org)
    conversation = _in("escalated", org)
    transition_conversation(conversation, "human_active", assigned_to=staff)
    conversation.refresh_from_db()
    assert conversation.assigned_to == staff
    assert conversation.ai_paused is True
    assert conversation.handling_mode == "human_only"


@pytest.mark.django_db
@pytest.mark.parametrize("from_status", ["escalated", "human_active"])
def test_return_to_ai_resets_pause_mode_and_assignee(from_status):
    org = make_org()
    staff = make_membership(org)
    conversation = _in(from_status, org, assigned_to=staff)
    transition_conversation(conversation, "open_ai")
    conversation.refresh_from_db()
    assert conversation.ai_paused is False
    assert conversation.handling_mode == "ai_only"
    assert conversation.assigned_to is None


@pytest.mark.django_db
@pytest.mark.parametrize("from_status", ["resolved", "closed"])
def test_reopen_to_ai_clears_the_resolution(from_status):
    conversation = _in(from_status)
    reopen_conversation(conversation, to_status="open_ai")
    conversation.refresh_from_db()
    assert conversation.status == "open_ai"
    assert conversation.resolution_signal == "none"
    assert conversation.resolved_at is None
    assert conversation.ai_paused is False


@pytest.mark.django_db
@pytest.mark.parametrize("from_status", ["resolved", "closed"])
def test_reopen_straight_to_a_human(from_status):
    conversation = _in(from_status)
    reopen_conversation(conversation, to_status="human_active")
    conversation.refresh_from_db()
    assert conversation.status == "human_active"
    assert conversation.ai_paused is True
    assert conversation.handling_mode == "human_only"
    assert conversation.resolution_signal == "none"
    assert conversation.resolved_at is None


@pytest.mark.django_db
@pytest.mark.parametrize("target", ["escalated", "resolved", "closed", "bogus", None])
def test_reopen_must_name_open_ai_or_human_active(target):
    with pytest.raises(DomainValidationError):
        reopen_conversation(_in("resolved"), to_status=target)


@pytest.mark.django_db
@pytest.mark.parametrize("status", ["open_ai", "escalated", "human_active"])
def test_reopen_of_a_conversation_that_is_not_resolved_or_closed_is_a_conflict(status):
    with pytest.raises(DomainConflictError):
        reopen_conversation(_in(status), to_status="open_ai")


@pytest.mark.django_db
def test_conversation_is_never_left_stuck_after_a_full_cycle():
    conversation = _in("open_ai")
    escalate_conversation(conversation)
    transition_conversation(conversation, "human_active")
    resolve_conversation(conversation, resolution_signal="staff_resolved")
    close_conversation(conversation)
    reopen_conversation(conversation, to_status="open_ai")
    escalate_conversation(conversation)
    assert conversation.status == "escalated"


# --- tenant safety ----------------------------------------------------------


@pytest.mark.django_db
def test_assignee_from_another_organisation_is_refused_and_row_unchanged():
    foreign = make_membership(make_org(name="Other", slug="other"), "other@example.com")
    conversation = _in("escalated")
    before = Conversation.objects.values().get(pk=conversation.pk)
    with pytest.raises(ValidationError):
        transition_conversation(conversation, "human_active", assigned_to=foreign)
    assert Conversation.objects.values().get(pk=conversation.pk) == before
    assert _events() == []


# --- audit ------------------------------------------------------------------


@pytest.mark.django_db
def test_transition_writes_one_audit_event_with_no_content():
    org = make_org()
    staff = make_membership(org)
    conversation = _in("escalated", org)
    transition_conversation(conversation, "human_active", assigned_to=staff, actor=staff)
    [event] = _events()
    assert event.entity_type == "conversation"
    assert event.entity_ref == str(conversation.public_id)
    assert event.organisation_id == org.pk
    assert event.actor_membership_id == staff.pk
    assert event.actor_type == "member"
    assert event.redacted_payload == {
        "from": "escalated",
        "to": "human_active",
        "resolution_signal": "none",
    }


@pytest.mark.django_db
def test_system_transition_is_audited_as_system():
    escalate_conversation(_in("open_ai"))
    [event] = _events()
    assert event.actor_type == "system"
    assert event.actor_membership_id is None


# --- concurrency ------------------------------------------------------------


@pytest.mark.django_db(transaction=True)
def test_concurrent_escalations_have_exactly_one_winner():
    conversation = _in("open_ai")
    pk = conversation.pk

    def go(_):
        try:
            escalate_conversation(Conversation.objects.get(pk=pk))
            return "won"
        except DomainConflictError:
            return "lost"
        finally:
            connection.close()

    with ThreadPoolExecutor(max_workers=5) as pool:
        results = list(pool.map(go, range(5)))
    assert results.count("won") == 1
    assert results.count("lost") == 4
    assert len(_events()) == 1
    assert Conversation.objects.get(pk=pk).status == "escalated"
