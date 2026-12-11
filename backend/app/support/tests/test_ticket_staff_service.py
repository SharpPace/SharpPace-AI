"""Task 5.08 — staff ticket services (RED first).

Decisions encoded:
- TS1: `create_staff_ticket` always records source `staff`. The customer comes from
  the conversation (a mismatch is refused) or is given directly; every reference
  must belong to the organisation (DomainValidationError otherwise).
- TS2: `update_ticket` changes only status, priority, assigned_to and
  resolution_notes, on the locked row. Closed is terminal; resolved can reopen.
  Resolving stamps resolved_at; reopening clears it. A same-value change is a
  no-op (no write, no audit). Reopening onto a conversation that already has
  another open AI ticket is a DomainConflictError.
- TS3: the assignee must be an active member of the organisation.
- TS4: audit events carry ids and statuses only, never the summary or notes.
"""

import pytest
from django.apps import apps
from django.utils import timezone

from core.exceptions import DomainConflictError, DomainValidationError
from core.tests.factories import make_conversation, make_customer, make_membership, make_org
from support.models import SupportTicket
from support.services import create_staff_ticket, create_ticket, update_ticket


def _events(event_type):
    return list(apps.get_model("audit", "DomainAuditEvent").objects.filter(event_type=event_type))


def _other_org():
    return make_org(name="Other", slug="other-co")


def _ticket(org, **fields):
    return create_ticket(
        organisation=org, customer=make_customer(org), summary="Late order", **fields
    )


def _suspended(org, email):
    member = make_membership(org, email)
    type(member).objects.filter(pk=member.pk).update(status="suspended")
    return type(member).objects.get(pk=member.pk)


# ---- create ---------------------------------------------------------------


@pytest.mark.django_db
def test_create_for_a_customer_records_staff_source_and_audits():
    org = make_org()
    actor = make_membership(org, "a@example.com")
    customer = make_customer(org)
    ticket = create_staff_ticket(
        organisation=org, actor=actor, customer=customer, summary="Refund query", priority="high"
    )
    assert (ticket.source, ticket.status, ticket.priority) == ("staff", "open", "high")
    assert ticket.customer_id == customer.pk
    assert ticket.conversation_id is None
    [event] = _events("ticket.created")
    assert event.actor_membership_id == actor.pk
    assert event.redacted_payload == {
        "ticket_number": ticket.ticket_number,
        "source": "staff",
        "priority": "high",
    }


@pytest.mark.django_db
def test_create_from_a_conversation_takes_its_customer():
    org = make_org()
    conversation = make_conversation(org)
    ticket = create_staff_ticket(
        organisation=org,
        actor=make_membership(org, "a@example.com"),
        conversation=conversation,
        summary="Follow up",
    )
    assert ticket.conversation_id == conversation.pk
    assert ticket.customer_id == conversation.customer_id


@pytest.mark.django_db
def test_create_with_a_conversation_and_another_customer_is_refused():
    org = make_org()
    with pytest.raises(DomainValidationError):
        create_staff_ticket(
            organisation=org,
            actor=make_membership(org, "a@example.com"),
            conversation=make_conversation(org),
            customer=make_customer(org),
            summary="x",
        )
    assert SupportTicket.objects.count() == 0


@pytest.mark.django_db
def test_create_needs_a_conversation_or_a_customer():
    org = make_org()
    with pytest.raises(DomainValidationError):
        create_staff_ticket(
            organisation=org, actor=make_membership(org, "a@example.com"), summary="x"
        )


@pytest.mark.django_db
@pytest.mark.parametrize("kind", ["customer", "conversation", "assignee", "actor"])
def test_create_refuses_references_from_another_organisation(kind):
    org = make_org()
    other = _other_org()
    actor = make_membership(org, "a@example.com")
    args = {"customer": make_customer(org)}
    if kind == "customer":
        args = {"customer": make_customer(other)}
    elif kind == "conversation":
        args = {"conversation": make_conversation(other)}
    elif kind == "assignee":
        args["assigned_to"] = make_membership(other, "f@example.com")
    else:
        actor = make_membership(other, "f@example.com")
    with pytest.raises(DomainValidationError):
        create_staff_ticket(organisation=org, actor=actor, summary="x", **args)
    assert SupportTicket.objects.count() == 0


@pytest.mark.django_db
@pytest.mark.parametrize("summary", ["", "   ", "a" * 2001])
def test_create_refuses_a_bad_summary(summary):
    org = make_org()
    with pytest.raises(DomainValidationError):
        create_staff_ticket(
            organisation=org,
            actor=make_membership(org, "a@example.com"),
            customer=make_customer(org),
            summary=summary,
        )


@pytest.mark.django_db
@pytest.mark.parametrize("bad", [{"priority": "bogus"}, {"category": "x" * 65}])
def test_create_refuses_a_bad_priority_or_category(bad):
    org = make_org()
    with pytest.raises(DomainValidationError):
        create_staff_ticket(
            organisation=org,
            actor=make_membership(org, "a@example.com"),
            customer=make_customer(org),
            summary="x",
            **bad,
        )


@pytest.mark.django_db
def test_create_assigns_an_active_member_and_numbers_are_sequential():
    org = make_org()
    actor = make_membership(org, "a@example.com")
    customer = make_customer(org)
    first = create_staff_ticket(
        organisation=org, actor=actor, customer=customer, summary="a", assigned_to=actor
    )
    second = create_staff_ticket(organisation=org, actor=actor, customer=customer, summary="b")
    assert first.assigned_to_id == actor.pk
    assert (first.ticket_number, second.ticket_number) == (1, 2)


@pytest.mark.django_db
def test_create_refuses_an_inactive_assignee():
    org = make_org()
    with pytest.raises(DomainValidationError):
        create_staff_ticket(
            organisation=org,
            actor=make_membership(org, "a@example.com"),
            customer=make_customer(org),
            summary="x",
            assigned_to=_suspended(org, "g@example.com"),
        )


# ---- update ---------------------------------------------------------------


@pytest.mark.django_db
def test_update_priority_is_audited_without_content():
    org = make_org()
    actor = make_membership(org, "a@example.com")
    ticket = _ticket(org)
    update_ticket(ticket, actor=actor, priority="urgent")
    ticket.refresh_from_db()
    assert ticket.priority == "urgent"
    [event] = _events("ticket.updated")
    assert event.actor_membership_id == actor.pk
    assert event.redacted_payload == {"fields": ["priority"], "priority": "urgent"}


@pytest.mark.django_db
def test_update_assignee_and_unassign():
    org = make_org()
    actor = make_membership(org, "a@example.com")
    other = make_membership(org, "o@example.com")
    ticket = _ticket(org)
    update_ticket(ticket, actor=actor, assigned_to=other)
    assert SupportTicket.objects.get(pk=ticket.pk).assigned_to == other
    update_ticket(ticket, actor=actor, assigned_to=None)
    assert SupportTicket.objects.get(pk=ticket.pk).assigned_to is None
    payloads = [e.redacted_payload for e in _events("ticket.updated")]
    assert {"fields": ["assigned_to"], "assigned_to": str(other.public_id)} in payloads
    assert {"fields": ["assigned_to"], "assigned_to": None} in payloads


@pytest.mark.django_db
@pytest.mark.parametrize("kind", ["foreign", "inactive"])
def test_update_refuses_a_bad_assignee(kind):
    org = make_org()
    actor = make_membership(org, "a@example.com")
    bad = (
        make_membership(_other_org(), "f@example.com")
        if kind == "foreign"
        else _suspended(org, "g@example.com")
    )
    ticket = _ticket(org)
    with pytest.raises(DomainValidationError):
        update_ticket(ticket, actor=actor, assigned_to=bad)
    assert SupportTicket.objects.get(pk=ticket.pk).assigned_to is None


@pytest.mark.django_db
def test_update_refuses_an_actor_from_another_organisation():
    org = make_org()
    foreign = make_membership(_other_org(), "f@example.com")
    with pytest.raises(DomainValidationError):
        update_ticket(_ticket(org), actor=foreign, priority="high")


@pytest.mark.django_db
def test_update_needs_a_change_and_known_fields_only():
    org = make_org()
    actor = make_membership(org, "a@example.com")
    ticket = _ticket(org)
    with pytest.raises(DomainValidationError):
        update_ticket(ticket, actor=actor)
    with pytest.raises(TypeError):
        update_ticket(ticket, actor=actor, summary="rewritten")
    with pytest.raises(TypeError):
        update_ticket(ticket, actor=actor, source="ai")


@pytest.mark.django_db
def test_same_value_update_is_a_no_op():
    org = make_org()
    ticket = _ticket(org)
    update_ticket(
        ticket, actor=make_membership(org, "a@example.com"), priority="normal", status="open"
    )
    assert _events("ticket.updated") == []


@pytest.mark.django_db
@pytest.mark.parametrize("priority", ["bogus", "", None])
def test_update_refuses_a_bad_priority(priority):
    org = make_org()
    with pytest.raises(DomainValidationError):
        update_ticket(_ticket(org), actor=make_membership(org, "a@example.com"), priority=priority)


@pytest.mark.django_db
def test_update_resolution_notes_are_bounded_and_audited_by_field_only():
    org = make_org()
    actor = make_membership(org, "a@example.com")
    ticket = _ticket(org)
    with pytest.raises(DomainValidationError):
        update_ticket(ticket, actor=actor, resolution_notes="n" * 2001)
    update_ticket(ticket, actor=actor, resolution_notes="Sent a replacement")
    assert SupportTicket.objects.get(pk=ticket.pk).resolution_notes == "Sent a replacement"
    [event] = _events("ticket.updated")
    assert event.redacted_payload == {"fields": ["resolution_notes"]}


LEGAL = [
    ("open", "in_progress"),
    ("open", "waiting_customer"),
    ("open", "resolved"),
    ("open", "closed"),
    ("in_progress", "open"),
    ("in_progress", "waiting_customer"),
    ("in_progress", "resolved"),
    ("waiting_customer", "in_progress"),
    ("waiting_customer", "resolved"),
    ("resolved", "open"),
    ("resolved", "in_progress"),
    ("resolved", "closed"),
]


def _in_status(org, status):
    ticket = _ticket(org)
    fields = {"status": status}
    if status in ("resolved", "closed"):
        fields["resolved_at"] = timezone.now()
    SupportTicket.objects.filter(pk=ticket.pk).update(**fields)
    return SupportTicket.objects.get(pk=ticket.pk)


@pytest.mark.django_db
@pytest.mark.parametrize(("start", "end"), LEGAL)
def test_legal_status_moves(start, end):
    org = make_org()
    ticket = _in_status(org, start)
    update_ticket(ticket, actor=make_membership(org, "a@example.com"), status=end)
    ticket.refresh_from_db()
    assert ticket.status == end
    stamped = end == "resolved" or (start == "resolved" and end == "closed")
    assert (ticket.resolved_at is not None) is stamped
    [event] = _events("ticket.updated")
    assert event.redacted_payload == {
        "fields": ["status"],
        "from_status": start,
        "to_status": end,
    }


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("start", "end"),
    [
        ("closed", "open"),
        ("closed", "in_progress"),
        ("closed", "resolved"),
        ("resolved", "waiting_customer"),
    ],
)
def test_illegal_status_moves_are_conflicts(start, end):
    org = make_org()
    ticket = _in_status(org, start)
    before = SupportTicket.objects.values().get(pk=ticket.pk)
    with pytest.raises(DomainConflictError):
        update_ticket(ticket, actor=make_membership(org, "a@example.com"), status=end)
    assert SupportTicket.objects.values().get(pk=ticket.pk) == before


@pytest.mark.django_db
def test_unknown_status_is_a_validation_error():
    org = make_org()
    with pytest.raises(DomainValidationError):
        update_ticket(_ticket(org), actor=make_membership(org, "a@example.com"), status="bogus")


@pytest.mark.django_db
def test_reopen_clears_resolved_at_and_resolve_stamps_it():
    org = make_org()
    actor = make_membership(org, "a@example.com")
    ticket = _ticket(org)
    update_ticket(ticket, actor=actor, status="resolved")
    assert SupportTicket.objects.get(pk=ticket.pk).resolved_at is not None
    update_ticket(ticket, actor=actor, status="open")
    assert SupportTicket.objects.get(pk=ticket.pk).resolved_at is None


@pytest.mark.django_db
def test_update_decides_on_the_database_row():
    org = make_org()
    ticket = _ticket(org)
    stale = SupportTicket.objects.get(pk=ticket.pk)
    SupportTicket.objects.filter(pk=ticket.pk).update(status="closed", resolved_at=timezone.now())
    with pytest.raises(DomainConflictError):
        update_ticket(stale, actor=make_membership(org, "a@example.com"), status="in_progress")


@pytest.mark.django_db
def test_reopening_beside_another_open_ai_ticket_is_a_conflict():
    org = make_org()
    conversation = make_conversation(org)
    old = create_ticket(
        organisation=org,
        customer=conversation.customer,
        summary="first",
        conversation=conversation,
        source="ai",
    )
    SupportTicket.objects.filter(pk=old.pk).update(status="resolved", resolved_at=timezone.now())
    create_ticket(
        organisation=org,
        customer=conversation.customer,
        summary="second",
        conversation=conversation,
        source="ai",
    )
    with pytest.raises(DomainConflictError):
        update_ticket(
            SupportTicket.objects.get(pk=old.pk),
            actor=make_membership(org, "a@example.com"),
            status="open",
        )
    assert SupportTicket.objects.get(pk=old.pk).status == "resolved"


@pytest.mark.django_db
def test_assigned_scope_field_is_declared():
    assert SupportTicket.SCOPE_ASSIGNED_FIELD == "assigned_to"
