"""Task 5.07 — assign_conversation service tests (Phase 9).

Written before the implementation (RED first).

Decisions these tests encode:

- AS1: only an escalated or human_active conversation can be (re)assigned or
  unassigned; anything else is a DomainConflictError and nothing changes.
- AS2: the assignee must be an active member of the conversation's organisation
  (DomainValidationError otherwise); `None` unassigns. The actor, when given,
  must belong to the same organisation.
- AS3: assignment never changes status, ai_paused or handling_mode.
- AS4: it writes a `conversation.assigned` audit event with the member id only.
- AS5: it is decided on the locked database row, not the caller's copy.
- AS6: `Conversation.SCOPE_ASSIGNED_FIELD` is "assigned_to" so the assigned
  scope (RBAC) filters on it.
"""

import pytest
from django.apps import apps
from django.utils import timezone

from conversations.models import Conversation
from conversations.services import assign_conversation
from conversations.tests.helpers import make_conversation, make_membership, make_org
from core.exceptions import DomainConflictError, DomainValidationError


def _in(status, org=None, **extra):
    fields = {"status": status}
    if status in ("escalated", "human_active"):
        fields |= {"ai_paused": True, "handling_mode": "human_only"}
    if status in ("resolved", "closed"):
        fields |= {"resolution_signal": "staff_resolved", "resolved_at": timezone.now()}
    return make_conversation(org, **(fields | extra))


def _events():
    model = apps.get_model("audit", "DomainAuditEvent")
    return list(model.objects.filter(event_type="conversation.assigned"))


@pytest.mark.unit
def test_assigned_scope_field_is_declared():
    assert Conversation.SCOPE_ASSIGNED_FIELD == "assigned_to"


@pytest.mark.django_db
@pytest.mark.parametrize("status", ["escalated", "human_active"])
def test_assign_sets_the_assignee_without_touching_the_handover(status):
    org = make_org()
    staff = make_membership(org)
    conversation = _in(status, org)
    assign_conversation(conversation, assignee=staff)
    conversation.refresh_from_db()
    assert conversation.assigned_to == staff
    assert conversation.status == status
    assert conversation.ai_paused is True
    assert conversation.handling_mode == "human_only"


@pytest.mark.django_db
def test_reassign_replaces_and_none_unassigns():
    org = make_org()
    first = make_membership(org, "first@example.com")
    second = make_membership(org, "second@example.com")
    conversation = _in("human_active", org, assigned_to=first)
    assign_conversation(conversation, assignee=second)
    assert Conversation.objects.get(pk=conversation.pk).assigned_to == second
    assign_conversation(conversation, assignee=None)
    unassigned = Conversation.objects.get(pk=conversation.pk)
    assert unassigned.assigned_to is None
    assert unassigned.status == "human_active"


@pytest.mark.django_db
@pytest.mark.parametrize("status", ["open_ai", "resolved", "closed"])
def test_assign_outside_a_staff_conversation_is_a_conflict(status):
    org = make_org()
    conversation = _in(status, org)
    before = Conversation.objects.values().get(pk=conversation.pk)
    with pytest.raises(DomainConflictError):
        assign_conversation(conversation, assignee=make_membership(org))
    assert Conversation.objects.values().get(pk=conversation.pk) == before
    assert _events() == []


@pytest.mark.django_db
def test_assign_decides_on_the_database_row():
    org = make_org()
    staff = make_membership(org)
    conversation = _in("escalated", org)
    stale = Conversation.objects.get(pk=conversation.pk)
    Conversation.objects.filter(pk=conversation.pk).update(
        status="open_ai", ai_paused=False, handling_mode="ai_only"
    )
    with pytest.raises(DomainConflictError):
        assign_conversation(stale, assignee=staff)


@pytest.mark.django_db
def test_assignee_must_be_in_the_same_organisation():
    conversation = _in("escalated")
    foreign = make_membership(make_org(name="Other", slug="other"), "foreign@example.com")
    with pytest.raises(DomainValidationError):
        assign_conversation(conversation, assignee=foreign)
    assert Conversation.objects.get(pk=conversation.pk).assigned_to is None


@pytest.mark.django_db
@pytest.mark.parametrize("status", ["suspended", "revoked", "expired"])
def test_assignee_must_be_active(status):
    org = make_org()
    staff = make_membership(org)
    type(staff).objects.filter(pk=staff.pk).update(status=status)
    conversation = _in("escalated", org)
    with pytest.raises(DomainValidationError):
        assign_conversation(conversation, assignee=type(staff).objects.get(pk=staff.pk))


@pytest.mark.django_db
def test_actor_must_belong_to_the_organisation():
    org = make_org()
    conversation = _in("escalated", org)
    foreign = make_membership(make_org(name="Other", slug="other"), "foreign@example.com")
    with pytest.raises(DomainValidationError):
        assign_conversation(conversation, assignee=make_membership(org), actor=foreign)


@pytest.mark.django_db
def test_assignment_is_audited_with_member_ids_only():
    org = make_org()
    staff = make_membership(org, "staff@example.com")
    manager = make_membership(org, "manager@example.com")
    conversation = _in("escalated", org)
    assign_conversation(conversation, assignee=staff, actor=manager)
    [event] = _events()
    assert event.entity_ref == str(conversation.public_id)
    assert event.organisation_id == org.pk
    assert event.actor_membership_id == manager.pk
    assert event.redacted_payload == {"assigned_to": str(staff.public_id)}


@pytest.mark.django_db
def test_unassign_is_audited_as_null():
    org = make_org()
    conversation = _in("human_active", org, assigned_to=make_membership(org))
    assign_conversation(conversation, assignee=None)
    [event] = _events()
    assert event.redacted_payload == {"assigned_to": None}
    assert event.actor_type == "system"
