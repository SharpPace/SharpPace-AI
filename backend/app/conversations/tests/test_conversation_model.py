"""Task 4.08 — Conversation model tests (Phase 9).

Written before the implementation (RED first). Source: phase_9_conversation_and_human_support_revised.md,
Task 4.08, PRD 8.3 and 12.1.

Decisions these tests encode:

- CV1: `Conversation` inherits `TenantOwnedModel`; `public_id` unique non-editable UUID.
- CV2: `status` is open_ai, escalated, human_active, resolved, closed (default open_ai).
- CV3: `handling_mode` is ai_only, human_assisted, human_only (default ai_only);
  `ai_paused` defaults False; `channel` is widget (default).
- CV4: `resolution_signal` is none, customer_confirmed, staff_resolved,
  verified_completion, inactive_closed (default none); `resolved_at` nullable.
- CV5: an AI reply alone never resolves: the database refuses `resolved_at` with
  signal none or inactive_closed, and refuses status `resolved` with signal none.
- CV6: escalated and human_active conversations must have `ai_paused=True`
  (database check; the handover gate in Task 9.04 relies on it).
- CV7: OB-2: agent, customer and assigned_to must be in the same organisation,
  refused by `save()`/`clean()` (ValidationError) and by composite foreign keys
  in the database (IntegrityError, checked with bulk_create which skips save()).
- CV8: `(organisation, id)` unique (`conversation_org_id_key`) for the Message FK.
- CV9: `__str__` carries no customer data.
"""

import uuid

import pytest
from django.apps import apps
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import CheckConstraint, UniqueConstraint
from django.utils import timezone

from conversations.models import Conversation, CustomerRecord
from conversations.tests.helpers import (
    make_agent,
    make_conversation,
    make_customer,
    make_membership,
    make_org,
)
from core.models import BaseModel
from core.tenancy import TenantManager, TenantOwnedModel


def _constraint(name):
    for constraint in Conversation._meta.constraints:
        if constraint.name == name:
            return constraint
    raise AssertionError(f"constraint {name!r} is missing from Conversation.Meta")


# --- Configuration (unit) ---------------------------------------------------


@pytest.mark.unit
def test_inherits_tenant_owned_base():
    assert Conversation._meta.app_label == "conversations"
    assert issubclass(Conversation, TenantOwnedModel)
    assert issubclass(Conversation, BaseModel)
    assert isinstance(Conversation._default_manager, TenantManager)


@pytest.mark.unit
def test_public_id_is_unique_non_editable_uuid():
    field = Conversation._meta.get_field("public_id")
    assert field.unique is True
    assert field.editable is False


@pytest.mark.unit
@pytest.mark.parametrize(
    "name", ["assigned_to", "resolved_at", "last_message_at", "retention_until"]
)
def test_nullable_fields(name):
    assert Conversation._meta.get_field(name).null is True


@pytest.mark.unit
@pytest.mark.parametrize("name", ["agent", "customer", "assigned_to"])
def test_references_skip_single_column_db_constraint(name):
    # The OB-2 composite FK (migration 0002) is the database guard instead.
    assert Conversation._meta.get_field(name).db_constraint is False


@pytest.mark.unit
def test_declares_constraints():
    assert isinstance(_constraint("conversation_org_id_key"), UniqueConstraint)
    assert _constraint("conversation_org_id_key").fields == ("organisation", "id")
    for name in (
        "conversation_status_valid",
        "conversation_handling_valid",
        "conversation_signal_valid",
        "conversation_channel_valid",
        "conversation_no_resolve_without_signal",
        "conversation_resolved_needs_signal",
        "conversation_paused_when_escalated",
    ):
        assert isinstance(_constraint(name), CheckConstraint)


# --- Persistence ------------------------------------------------------------


@pytest.mark.django_db
def test_create_with_defaults():
    conversation = make_conversation()
    assert isinstance(conversation.public_id, uuid.UUID)
    assert conversation.status == "open_ai"
    assert conversation.handling_mode == "ai_only"
    assert conversation.ai_paused is False
    assert conversation.channel == "widget"
    assert conversation.resolution_signal == "none"
    assert conversation.resolved_at is None
    assert conversation.assigned_to is None
    assert conversation.last_message_at is None


@pytest.mark.django_db
def test_str_has_no_customer_data():
    org = make_org()
    customer = CustomerRecord.objects.create(organisation=org, email="sam@example.com")
    conversation = make_conversation(org, customer=customer)
    assert "sam@example.com" not in str(conversation)
    assert str(conversation.public_id) in str(conversation)


@pytest.mark.django_db
@pytest.mark.parametrize(
    "field,value",
    [
        ("status", "bogus"),
        ("handling_mode", "bogus"),
        ("resolution_signal", "bogus"),
        ("channel", "bogus"),
    ],
)
def test_invalid_choice_values_are_refused_by_database(field, value):
    org = make_org()
    with pytest.raises(IntegrityError), transaction.atomic():
        Conversation.objects.bulk_create(
            [
                Conversation(
                    organisation=org,
                    agent=make_agent(org),
                    customer=make_customer(org),
                    **{field: value},
                )
            ]
        )


@pytest.mark.django_db
def test_ai_reply_cannot_set_resolved_at_without_a_signal():
    with pytest.raises(IntegrityError), transaction.atomic():
        make_conversation(resolved_at=timezone.now())


@pytest.mark.django_db
def test_inactive_closed_never_counts_as_resolved():
    with pytest.raises(IntegrityError), transaction.atomic():
        make_conversation(
            status="closed", resolution_signal="inactive_closed", resolved_at=timezone.now()
        )


@pytest.mark.django_db
def test_inactive_closed_without_resolved_at_is_allowed():
    conversation = make_conversation(status="closed", resolution_signal="inactive_closed")
    assert conversation.resolved_at is None


@pytest.mark.django_db
def test_status_resolved_requires_a_real_signal():
    with pytest.raises(IntegrityError), transaction.atomic():
        make_conversation(status="resolved")


@pytest.mark.django_db
@pytest.mark.parametrize("signal", ["customer_confirmed", "staff_resolved", "verified_completion"])
def test_resolved_with_valid_signal_is_allowed(signal):
    conversation = make_conversation(
        status="resolved", resolution_signal=signal, resolved_at=timezone.now()
    )
    assert conversation.resolved_at is not None


@pytest.mark.django_db
@pytest.mark.parametrize("status", ["escalated", "human_active"])
def test_escalated_requires_ai_paused(status):
    with pytest.raises(IntegrityError), transaction.atomic():
        make_conversation(status=status, ai_paused=False)


@pytest.mark.django_db
@pytest.mark.parametrize("status", ["escalated", "human_active"])
def test_escalated_with_ai_paused_is_allowed(status):
    assert make_conversation(status=status, ai_paused=True).ai_paused is True


@pytest.mark.django_db
def test_assigned_to_same_organisation_is_allowed():
    org = make_org()
    staff = make_membership(org)
    conversation = make_conversation(org, assigned_to=staff)
    assert conversation.assigned_to == staff


@pytest.mark.django_db
def test_tenant_manager_scopes_to_organisation():
    mine = make_conversation()
    make_conversation(make_org(name="Other", slug="other"))
    assert list(Conversation.objects.for_organisation(mine.organisation)) == [mine]


# --- Tenant consistency (app layer) -----------------------------------------


@pytest.mark.django_db
@pytest.mark.parametrize("reference", ["agent", "customer", "assigned_to"])
def test_cross_tenant_reference_is_refused_by_save(reference):
    org = make_org()
    other = make_org(name="Other", slug="other")
    foreign = {
        "agent": lambda: make_agent(other),
        "customer": lambda: make_customer(other),
        "assigned_to": lambda: make_membership(other, "other-staff@example.com"),
    }[reference]()
    kwargs = {"agent": make_agent(org), "customer": make_customer(org), reference: foreign}
    with pytest.raises(ValidationError):
        Conversation.objects.create(organisation=org, **kwargs)


@pytest.mark.django_db
@pytest.mark.parametrize("reference", ["agent", "customer", "assigned_to"])
def test_cross_tenant_reference_is_refused_by_clean(reference):
    org = make_org()
    other = make_org(name="Other", slug="other")
    foreign = {
        "agent": lambda: make_agent(other),
        "customer": lambda: make_customer(other),
        "assigned_to": lambda: make_membership(other, "other-staff@example.com"),
    }[reference]()
    kwargs = {"agent": make_agent(org), "customer": make_customer(org), reference: foreign}
    with pytest.raises(ValidationError):
        Conversation(organisation=org, **kwargs).clean()


# --- Tenant consistency (database layer, OB-2 composite FKs) ----------------


@pytest.mark.django_db
@pytest.mark.parametrize("reference", ["agent", "customer", "assigned_to"])
def test_cross_tenant_reference_is_refused_by_database(reference):
    org = make_org()
    other = make_org(name="Other", slug="other")
    foreign = {
        "agent": lambda: make_agent(other),
        "customer": lambda: make_customer(other),
        "assigned_to": lambda: make_membership(other, "other-staff@example.com"),
    }[reference]()
    kwargs = {"agent": make_agent(org), "customer": make_customer(org), reference: foreign}
    with pytest.raises(IntegrityError), transaction.atomic():
        Conversation.objects.bulk_create([Conversation(organisation=org, **kwargs)])


@pytest.mark.django_db
def test_membership_has_composite_key_for_assignment():
    names = {
        c.name for c in apps.get_model("organisations", "OrganisationMembership")._meta.constraints
    }
    assert "org_membership_org_id_key" in names
