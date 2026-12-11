"""Task 4.11 — SupportTicket model and service tests (Phase 9).

Written before the implementation (RED first). Source: phase_9_conversation_and_human_support_revised.md,
Task 4.11, and Phase 8 Task 8.08 (one open AI ticket per conversation).

Decisions these tests encode:

- ST1: `SupportTicket` inherits `TenantOwnedModel`; `public_id` unique UUID.
- ST2: `ticket_number` is a per-organisation sequence starting at 1, unique per
  organisation, allocated under a row lock on a per-organisation counter, so
  concurrent creates are gap-free. A failed create does not burn a number.
- ST3: `status` open/in_progress/waiting_customer/resolved/closed (default open);
  `priority` low/normal/high/urgent (default normal); `source` ai/staff (default staff).
- ST4: `resolved_at` is required for `resolved`, and must be empty for open,
  in_progress and waiting_customer (database checks).
- ST5: at most one open (open or in_progress) AI ticket per (organisation,
  conversation) (partial unique index); staff tickets and other states are free.
- ST6: OB-2: conversation, customer and assigned_to are in the ticket's
  organisation (ValidationError in save/clean; composite FKs in the database).
  A ticket's customer must also be its conversation's customer (app layer).
- ST7: `summary` is non-empty and at most 2,000 characters.
- ST8: `create_ai_ticket_if_none_open` returns (existing, False) when the
  conversation already has an open AI ticket, also under concurrency.
"""

import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from django.core.exceptions import ValidationError
from django.db import DataError, IntegrityError, connection, transaction
from django.db.models import CheckConstraint, UniqueConstraint
from django.utils import timezone

from core.models import BaseModel
from core.tenancy import TenantManager, TenantOwnedModel
from core.tests.factories import (
    make_conversation,
    make_customer,
    make_membership,
    make_org,
)
from support.models import SupportTicket
from support.services import create_ai_ticket_if_none_open, create_ticket


def _constraint(name):
    for constraint in SupportTicket._meta.constraints:
        if constraint.name == name:
            return constraint
    raise AssertionError(f"constraint {name!r} is missing from SupportTicket.Meta")


def _ticket(org, customer=None, **extra):
    customer = customer or make_customer(org)
    extra.setdefault("ticket_number", SupportTicket.objects.filter(organisation=org).count() + 1)
    extra.setdefault("summary", "Order not delivered")
    return SupportTicket.objects.create(organisation=org, customer=customer, **extra)


# --- Configuration (unit) ---------------------------------------------------


@pytest.mark.unit
def test_inherits_tenant_owned_base():
    assert SupportTicket._meta.app_label == "support"
    assert issubclass(SupportTicket, TenantOwnedModel)
    assert issubclass(SupportTicket, BaseModel)
    assert isinstance(SupportTicket._default_manager, TenantManager)


@pytest.mark.unit
def test_public_id_is_unique_non_editable_uuid():
    field = SupportTicket._meta.get_field("public_id")
    assert field.unique is True
    assert field.editable is False


@pytest.mark.unit
@pytest.mark.parametrize("name", ["conversation", "assigned_to", "category", "resolved_at"])
def test_nullable_fields(name):
    assert SupportTicket._meta.get_field(name).null is True


@pytest.mark.unit
@pytest.mark.parametrize("name", ["conversation", "customer", "assigned_to"])
def test_references_skip_single_column_db_constraint(name):
    assert SupportTicket._meta.get_field(name).db_constraint is False


@pytest.mark.unit
def test_declares_constraints():
    assert _constraint("ticket_org_id_key").fields == ("organisation", "id")
    assert _constraint("ticket_org_number_unique").fields == ("organisation", "ticket_number")
    assert isinstance(_constraint("ticket_one_open_ai_per_conversation"), UniqueConstraint)
    for name in (
        "ticket_status_valid",
        "ticket_priority_valid",
        "ticket_source_valid",
        "ticket_number_positive",
        "ticket_resolved_has_timestamp",
        "ticket_open_has_no_resolved_at",
        "ticket_summary_present",
        "ticket_summary_max_length",
    ):
        assert isinstance(_constraint(name), CheckConstraint)


# --- Persistence ------------------------------------------------------------


@pytest.mark.django_db
def test_create_with_defaults():
    ticket = _ticket(make_org())
    assert isinstance(ticket.public_id, uuid.UUID)
    assert ticket.status == "open"
    assert ticket.priority == "normal"
    assert ticket.source == "staff"
    assert ticket.category is None
    assert ticket.assigned_to is None
    assert ticket.resolution_notes == ""
    assert ticket.resolved_at is None


@pytest.mark.django_db
def test_str_has_no_summary_or_customer_data():
    ticket = _ticket(make_org(), summary="secret order 99")
    assert "secret" not in str(ticket)
    assert f"#{ticket.ticket_number}" in str(ticket)


@pytest.mark.django_db
def test_ticket_number_unique_per_organisation_but_reusable_across_organisations():
    org = make_org()
    _ticket(org, ticket_number=1)
    with pytest.raises(IntegrityError), transaction.atomic():
        _ticket(org, ticket_number=1)
    _ticket(make_org(), ticket_number=1)


@pytest.mark.django_db
def test_ticket_number_must_be_positive():
    with pytest.raises(IntegrityError), transaction.atomic():
        _ticket(make_org(), ticket_number=0)


@pytest.mark.django_db
@pytest.mark.parametrize(
    "field,value",
    [("status", "bogus"), ("priority", "bogus"), ("source", "bogus")],
)
def test_invalid_choice_values_are_refused_by_database(field, value):
    org = make_org()
    with pytest.raises(IntegrityError), transaction.atomic():
        SupportTicket.objects.bulk_create(
            [
                SupportTicket(
                    organisation=org,
                    customer=make_customer(org),
                    ticket_number=1,
                    summary="x",
                    **{field: value},
                )
            ]
        )


@pytest.mark.django_db
def test_resolved_requires_resolved_at():
    with pytest.raises(IntegrityError), transaction.atomic():
        _ticket(make_org(), status="resolved")


@pytest.mark.django_db
def test_resolved_with_timestamp_allowed():
    ticket = _ticket(make_org(), status="resolved", resolved_at=timezone.now())
    assert ticket.resolved_at is not None


@pytest.mark.django_db
@pytest.mark.parametrize("status", ["open", "in_progress", "waiting_customer"])
def test_open_states_must_not_have_resolved_at(status):
    with pytest.raises(IntegrityError), transaction.atomic():
        _ticket(make_org(), status=status, resolved_at=timezone.now())


@pytest.mark.django_db
def test_summary_must_be_present_and_bounded():
    org = make_org()
    with pytest.raises(IntegrityError), transaction.atomic():
        _ticket(org, summary="")
    _ticket(org, ticket_number=1, summary="a" * 2000)
    with pytest.raises((IntegrityError, DataError)), transaction.atomic():
        _ticket(org, ticket_number=2, summary="a" * 2001)


@pytest.mark.django_db
def test_tenant_manager_scopes_to_organisation():
    org = make_org()
    mine = _ticket(org)
    _ticket(make_org())
    assert list(SupportTicket.objects.for_organisation(org)) == [mine]


# --- One open AI ticket per conversation ------------------------------------


@pytest.mark.django_db
@pytest.mark.parametrize("open_status", ["open", "in_progress"])
def test_second_open_ai_ticket_for_a_conversation_is_refused(open_status):
    org = make_org()
    customer = make_customer(org)
    conversation = make_conversation(org, customer)
    _ticket(org, customer, conversation=conversation, source="ai", status=open_status)
    with pytest.raises(IntegrityError), transaction.atomic():
        _ticket(org, customer, conversation=conversation, source="ai", ticket_number=2)


@pytest.mark.django_db
def test_new_ai_ticket_allowed_once_previous_is_no_longer_open():
    org = make_org()
    customer = make_customer(org)
    conversation = make_conversation(org, customer)
    _ticket(
        org,
        customer,
        conversation=conversation,
        source="ai",
        status="resolved",
        resolved_at=timezone.now(),
    )
    _ticket(org, customer, conversation=conversation, source="ai", ticket_number=2)


@pytest.mark.django_db
def test_waiting_customer_ai_ticket_does_not_block_a_new_one():
    org = make_org()
    customer = make_customer(org)
    conversation = make_conversation(org, customer)
    _ticket(org, customer, conversation=conversation, source="ai", status="waiting_customer")
    _ticket(org, customer, conversation=conversation, source="ai", ticket_number=2)


@pytest.mark.django_db
def test_staff_tickets_are_not_limited_per_conversation():
    org = make_org()
    customer = make_customer(org)
    conversation = make_conversation(org, customer)
    _ticket(org, customer, conversation=conversation, source="staff")
    _ticket(org, customer, conversation=conversation, source="staff", ticket_number=2)


@pytest.mark.django_db
def test_ai_tickets_in_different_conversations_are_independent():
    org = make_org()
    customer = make_customer(org)
    _ticket(org, customer, conversation=make_conversation(org, customer), source="ai")
    _ticket(
        org, customer, conversation=make_conversation(org, customer), source="ai", ticket_number=2
    )


# --- Tenant consistency (app layer) -----------------------------------------


def _foreign(reference):
    other = make_org()
    return {
        "conversation": lambda: make_conversation(other),
        "customer": lambda: make_customer(other),
        "assigned_to": lambda: make_membership(other),
    }[reference]()


@pytest.mark.django_db
@pytest.mark.parametrize("reference", ["conversation", "customer", "assigned_to"])
def test_cross_tenant_reference_is_refused_by_save_and_clean(reference):
    org = make_org()
    kwargs = {"customer": make_customer(org), reference: _foreign(reference)}
    with pytest.raises(ValidationError):
        SupportTicket.objects.create(organisation=org, ticket_number=1, summary="x", **kwargs)
    with pytest.raises(ValidationError):
        SupportTicket(organisation=org, ticket_number=1, summary="x", **kwargs).clean()


@pytest.mark.django_db
def test_ticket_customer_must_match_conversation_customer():
    org = make_org()
    conversation = make_conversation(org)
    with pytest.raises(ValidationError):
        _ticket(org, make_customer(org), conversation=conversation)


# --- Tenant consistency (database layer, OB-2) ------------------------------


@pytest.mark.django_db
@pytest.mark.parametrize("reference", ["conversation", "customer", "assigned_to"])
def test_cross_tenant_reference_is_refused_by_database(reference):
    org = make_org()
    kwargs = {"customer": make_customer(org), reference: _foreign(reference)}
    with pytest.raises(IntegrityError), transaction.atomic():
        SupportTicket.objects.bulk_create(
            [SupportTicket(organisation=org, ticket_number=1, summary="x", **kwargs)]
        )


# --- create_ticket service ---------------------------------------------------


@pytest.mark.django_db
def test_create_ticket_numbers_are_sequential_per_organisation():
    org, other = make_org(), make_org()
    numbers = [
        create_ticket(organisation=org, customer=make_customer(org), summary="a").ticket_number,
        create_ticket(organisation=org, customer=make_customer(org), summary="b").ticket_number,
        create_ticket(organisation=other, customer=make_customer(other), summary="c").ticket_number,
    ]
    assert numbers == [1, 2, 1]


@pytest.mark.django_db
def test_create_ticket_failure_does_not_burn_a_number():
    org = make_org()
    with pytest.raises(IntegrityError):
        create_ticket(organisation=org, customer=make_customer(org), summary="")
    ticket = create_ticket(organisation=org, customer=make_customer(org), summary="ok")
    assert ticket.ticket_number == 1


@pytest.mark.django_db
def test_create_ticket_passes_fields_through():
    org = make_org()
    staff = make_membership(org)
    ticket = create_ticket(
        organisation=org,
        customer=make_customer(org),
        summary="Refund query",
        priority="high",
        category="billing",
        assigned_to=staff,
    )
    assert (ticket.priority, ticket.category, ticket.assigned_to) == ("high", "billing", staff)
    assert ticket.source == "staff"


@pytest.mark.django_db
def test_create_ticket_rejects_unknown_fields():
    org = make_org()
    with pytest.raises(TypeError):
        create_ticket(organisation=org, customer=make_customer(org), summary="x", bogus=1)


@pytest.mark.django_db(transaction=True)
def test_concurrent_creates_get_gap_free_numbers():
    org = make_org()
    customers = [make_customer(org) for _ in range(6)]

    def go(customer):
        try:
            return create_ticket(organisation=org, customer=customer, summary="x").ticket_number
        finally:
            connection.close()

    with ThreadPoolExecutor(max_workers=6) as pool:
        numbers = list(pool.map(go, customers))
    assert sorted(numbers) == [1, 2, 3, 4, 5, 6]


# --- create_ai_ticket_if_none_open -------------------------------------------


@pytest.mark.django_db
def test_ai_ticket_created_then_reused_while_open():
    org = make_org()
    customer = make_customer(org)
    conversation = make_conversation(org, customer)
    first, created_first = create_ai_ticket_if_none_open(
        conversation=conversation, summary="Late parcel", priority="normal"
    )
    again, created_again = create_ai_ticket_if_none_open(
        conversation=conversation, summary="Late parcel again"
    )
    assert (created_first, created_again) == (True, False)
    assert again.pk == first.pk
    assert first.source == "ai"
    assert first.customer_id == customer.pk
    assert SupportTicket.objects.filter(conversation=conversation).count() == 1


@pytest.mark.django_db
def test_ai_ticket_created_again_after_previous_resolved():
    conversation = make_conversation(make_org())
    first, _ = create_ai_ticket_if_none_open(conversation=conversation, summary="one")
    SupportTicket.objects.filter(pk=first.pk).update(status="resolved", resolved_at=timezone.now())
    second, created = create_ai_ticket_if_none_open(conversation=conversation, summary="two")
    assert created is True
    assert second.ticket_number == 2


@pytest.mark.django_db(transaction=True)
def test_concurrent_ai_ticket_requests_create_one_ticket():
    conversation = make_conversation(make_org())

    def go(_):
        try:
            ticket, created = create_ai_ticket_if_none_open(
                conversation=conversation, summary="parcel"
            )
            return ticket.pk, created
        finally:
            connection.close()

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(go, range(6)))
    assert len({pk for pk, _ in results}) == 1
    assert sum(1 for _, created in results if created) == 1
    assert SupportTicket.objects.filter(conversation=conversation).count() == 1
