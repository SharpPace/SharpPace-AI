"""Task 4.09 — Message model and append service tests (Phase 9).

Written before the implementation (RED first). Source: phase_9_conversation_and_human_support_revised.md,
Task 4.09 (and the allocation rule from Task 9.01).

Decisions these tests encode:

- MS1: `Message` inherits `TenantOwnedModel`; `public_id` unique non-editable UUID.
- MS2: `sequence_number` >= 1 and unique per conversation (database).
- MS3: `sender_type` is customer, agent, staff, system. A staff message needs
  `sender_membership`; every other sender must not have one (database check).
- MS4: `content` is non-empty and at most 10,000 characters (database check;
  the 4,000 widget cap is enforced by the widget API in Task 9.05).
- MS5: `delivery_status` pending/sent/failed (default sent); `answer_status`
  cited/partial/no_source or NULL, and only on agent messages;
  `ai_execution_status` succeeded/escalated/failed or NULL.
- MS6: `idempotency_key` is unique per conversation when non-empty; empty keys repeat.
- MS7: OB-2: conversation and sender_membership must be in the message's
  organisation (ValidationError in save/clean; composite FKs in the database).
- MS8: `append_message` allocates the next `sequence_number` under a row lock on
  the conversation, stamps `last_message_at`, and returns the original message
  for a repeated idempotency key (created=False) without adding a row.
- MS9: concurrent `append_message` calls give gap-free, unique sequence numbers.
"""

import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from django.core.exceptions import ValidationError
from django.db import DataError, IntegrityError, connection, transaction
from django.db.models import CheckConstraint, ProtectedError, UniqueConstraint

from conversations.models import Message
from conversations.services import append_message
from conversations.tests.helpers import make_conversation, make_membership, make_org
from core.models import BaseModel
from core.tenancy import TenantManager, TenantOwnedModel


def _constraint(name):
    for constraint in Message._meta.constraints:
        if constraint.name == name:
            return constraint
    raise AssertionError(f"constraint {name!r} is missing from Message.Meta")


def _msg(conversation, sequence=1, **extra):
    extra.setdefault("sender_type", "customer")
    extra.setdefault("content", "Where is my order?")
    return Message.objects.create(
        organisation=conversation.organisation,
        conversation=conversation,
        sequence_number=sequence,
        **extra,
    )


# --- Configuration (unit) ---------------------------------------------------


@pytest.mark.unit
def test_inherits_tenant_owned_base():
    assert Message._meta.app_label == "conversations"
    assert issubclass(Message, TenantOwnedModel)
    assert issubclass(Message, BaseModel)
    assert isinstance(Message._default_manager, TenantManager)


@pytest.mark.unit
def test_public_id_is_unique_non_editable_uuid():
    field = Message._meta.get_field("public_id")
    assert field.unique is True
    assert field.editable is False


@pytest.mark.unit
@pytest.mark.parametrize(
    "name", ["sender_membership", "answer_status", "ai_execution_status", "response_latency_ms"]
)
def test_nullable_fields(name):
    assert Message._meta.get_field(name).null is True


@pytest.mark.unit
@pytest.mark.parametrize("name", ["conversation", "sender_membership"])
def test_references_skip_single_column_db_constraint(name):
    assert Message._meta.get_field(name).db_constraint is False


@pytest.mark.unit
def test_declares_constraints():
    assert _constraint("message_org_id_key").fields == ("organisation", "id")
    assert isinstance(_constraint("message_conv_seq_unique"), UniqueConstraint)
    assert isinstance(_constraint("message_conv_idem_unique"), UniqueConstraint)
    for name in (
        "message_seq_positive",
        "message_sender_valid",
        "message_delivery_valid",
        "message_answer_status_valid",
        "message_ai_status_valid",
        "message_staff_has_membership",
        "message_answer_status_agent_only",
        "message_content_present",
        "message_content_max_length",
    ):
        assert isinstance(_constraint(name), CheckConstraint)


# --- Persistence ------------------------------------------------------------


@pytest.mark.django_db
def test_create_with_defaults():
    message = _msg(make_conversation())
    assert isinstance(message.public_id, uuid.UUID)
    assert message.delivery_status == "sent"
    assert message.citations == []
    assert message.correlation_id == ""
    assert message.root_execution_id == ""
    assert message.idempotency_key == ""
    assert message.answer_status is None
    assert message.sender_membership is None


@pytest.mark.django_db
def test_agent_message_carries_lineage_and_safe_citations():
    citations = [{"display_title": "Returns policy", "fetched_at": "2026-12-01T10:00:00Z"}]
    message = _msg(
        make_conversation(),
        sender_type="agent",
        content="You can return items within 14 days.",
        correlation_id="corr-1",
        root_execution_id="exec-1",
        agent_id="customer-support-agent",
        agent_version="1.0.0",
        answer_status="cited",
        citations=citations,
        response_latency_ms=1234,
        ai_execution_status="succeeded",
    )
    message.refresh_from_db()
    assert message.citations == citations
    assert message.response_latency_ms == 1234
    assert message.agent_id == "customer-support-agent"


@pytest.mark.django_db
def test_str_has_no_content():
    message = _msg(make_conversation(), content="my secret order 123")
    assert "secret" not in str(message)


@pytest.mark.django_db
def test_sequence_number_unique_per_conversation():
    conversation = make_conversation()
    _msg(conversation, 1)
    with pytest.raises(IntegrityError), transaction.atomic():
        _msg(conversation, 1)


@pytest.mark.django_db
def test_same_sequence_allowed_in_another_conversation():
    org = make_org()
    _msg(make_conversation(org), 1)
    _msg(make_conversation(org), 1)


@pytest.mark.django_db
def test_sequence_number_must_be_positive():
    with pytest.raises(IntegrityError), transaction.atomic():
        _msg(make_conversation(), 0)


@pytest.mark.django_db
@pytest.mark.parametrize(
    "field,value",
    [
        ("sender_type", "bogus"),
        ("delivery_status", "bogus"),
        ("answer_status", "bogus"),
        ("ai_execution_status", "bogus"),
    ],
)
def test_invalid_choice_values_are_refused_by_database(field, value):
    conversation = make_conversation()
    extra = {"sender_type": "agent"} if field == "answer_status" else {}
    extra[field] = value
    with pytest.raises(IntegrityError), transaction.atomic():
        Message.objects.bulk_create(
            [
                Message(
                    organisation=conversation.organisation,
                    conversation=conversation,
                    sequence_number=1,
                    content="hi",
                    **({"sender_type": "customer"} | extra),
                )
            ]
        )


@pytest.mark.django_db
def test_staff_message_requires_membership():
    with pytest.raises(IntegrityError), transaction.atomic():
        _msg(make_conversation(), sender_type="staff")


@pytest.mark.django_db
@pytest.mark.parametrize("sender", ["customer", "agent", "system"])
def test_non_staff_message_must_not_have_membership(sender):
    org = make_org()
    staff = make_membership(org)
    with pytest.raises(IntegrityError), transaction.atomic():
        _msg(make_conversation(org), sender_type=sender, sender_membership=staff)


@pytest.mark.django_db
def test_staff_message_with_membership_is_allowed():
    org = make_org()
    staff = make_membership(org)
    message = _msg(make_conversation(org), sender_type="staff", sender_membership=staff)
    assert message.sender_membership == staff


@pytest.mark.django_db
@pytest.mark.parametrize("sender", ["customer", "system"])
def test_answer_status_only_on_agent_messages(sender):
    with pytest.raises(IntegrityError), transaction.atomic():
        _msg(make_conversation(), sender_type=sender, answer_status="cited")


@pytest.mark.django_db
def test_empty_content_is_refused():
    with pytest.raises(IntegrityError), transaction.atomic():
        _msg(make_conversation(), content="")


@pytest.mark.django_db
def test_content_at_limit_allowed_and_over_limit_refused():
    conversation = make_conversation()
    _msg(conversation, 1, content="a" * 10_000)
    with pytest.raises((IntegrityError, DataError)), transaction.atomic():
        _msg(conversation, 2, content="a" * 10_001)


@pytest.mark.django_db
def test_idempotency_key_unique_per_conversation_when_non_empty():
    org = make_org()
    conversation = make_conversation(org)
    _msg(conversation, 1, idempotency_key="k1")
    with pytest.raises(IntegrityError), transaction.atomic():
        _msg(conversation, 2, idempotency_key="k1")
    _msg(make_conversation(org), 1, idempotency_key="k1")


@pytest.mark.django_db
def test_empty_idempotency_keys_may_repeat():
    conversation = make_conversation()
    _msg(conversation, 1)
    _msg(conversation, 2)


@pytest.mark.django_db
def test_membership_with_messages_cannot_be_deleted():
    org = make_org()
    staff = make_membership(org)
    conversation = make_conversation(org)
    _msg(conversation, 1, sender_type="staff", sender_membership=staff)
    with pytest.raises(ProtectedError):
        staff.delete()


# --- Tenant consistency ------------------------------------------------------


@pytest.mark.django_db
def test_cross_tenant_conversation_is_refused_by_save_and_clean():
    other_conversation = make_conversation(make_org(name="Other", slug="other"))
    org = make_org()
    with pytest.raises(ValidationError):
        Message.objects.create(
            organisation=org,
            conversation=other_conversation,
            sequence_number=1,
            sender_type="customer",
            content="hi",
        )
    with pytest.raises(ValidationError):
        Message(
            organisation=org,
            conversation=other_conversation,
            sequence_number=1,
            sender_type="customer",
            content="hi",
        ).clean()


@pytest.mark.django_db
def test_cross_tenant_membership_is_refused_by_save():
    org = make_org()
    foreign = make_membership(make_org(name="Other", slug="other"), "other@example.com")
    with pytest.raises(ValidationError):
        _msg(make_conversation(org), sender_type="staff", sender_membership=foreign)


@pytest.mark.django_db
def test_cross_tenant_conversation_is_refused_by_database():
    org = make_org()
    other_conversation = make_conversation(make_org(name="Other", slug="other"))
    with pytest.raises(IntegrityError), transaction.atomic():
        Message.objects.bulk_create(
            [
                Message(
                    organisation=org,
                    conversation=other_conversation,
                    sequence_number=1,
                    sender_type="customer",
                    content="hi",
                )
            ]
        )


@pytest.mark.django_db
def test_cross_tenant_membership_is_refused_by_database():
    org = make_org()
    foreign = make_membership(make_org(name="Other", slug="other"), "other@example.com")
    conversation = make_conversation(org)
    with pytest.raises(IntegrityError), transaction.atomic():
        Message.objects.bulk_create(
            [
                Message(
                    organisation=org,
                    conversation=conversation,
                    sequence_number=1,
                    sender_type="staff",
                    sender_membership=foreign,
                    content="hi",
                )
            ]
        )


# --- append_message service --------------------------------------------------


@pytest.mark.django_db
def test_append_assigns_increasing_sequence_numbers_and_stamps_last_message_at():
    conversation = make_conversation()
    first, created_first = append_message(conversation, sender_type="customer", content="one")
    second, _ = append_message(conversation, sender_type="agent", content="two")
    assert created_first is True
    assert (first.sequence_number, second.sequence_number) == (1, 2)
    conversation.refresh_from_db()
    assert conversation.last_message_at is not None


@pytest.mark.django_db
def test_append_repeated_idempotency_key_returns_original_without_new_row():
    conversation = make_conversation()
    first, created_first = append_message(
        conversation, sender_type="customer", content="one", idempotency_key="abc"
    )
    again, created_again = append_message(
        conversation, sender_type="customer", content="one", idempotency_key="abc"
    )
    assert created_first is True
    assert created_again is False
    assert again.pk == first.pk
    assert Message.objects.filter(conversation=conversation).count() == 1


@pytest.mark.django_db
def test_append_same_key_in_other_conversation_creates_a_new_message():
    org = make_org()
    first, _ = append_message(
        make_conversation(org), sender_type="customer", content="x", idempotency_key="abc"
    )
    second, created = append_message(
        make_conversation(org), sender_type="customer", content="x", idempotency_key="abc"
    )
    assert created is True
    assert second.pk != first.pk


@pytest.mark.django_db
def test_append_passes_metadata_through():
    message, _ = append_message(
        make_conversation(),
        sender_type="agent",
        content="answer",
        answer_status="no_source",
        correlation_id="c1",
        ai_execution_status="escalated",
    )
    assert message.answer_status == "no_source"
    assert message.correlation_id == "c1"
    assert message.ai_execution_status == "escalated"


@pytest.mark.django_db
def test_append_rejects_unknown_metadata_field():
    with pytest.raises(TypeError):
        append_message(make_conversation(), sender_type="customer", content="x", bogus="y")


@pytest.mark.django_db(transaction=True)
def test_concurrent_appends_get_unique_gap_free_sequence_numbers():
    conversation = make_conversation()
    pk = conversation.pk

    def send(i):
        try:
            from conversations.models import Conversation

            target = Conversation.objects.get(pk=pk)
            message, _ = append_message(target, sender_type="customer", content=f"m{i}")
            return message.sequence_number
        finally:
            connection.close()

    with ThreadPoolExecutor(max_workers=8) as pool:
        numbers = list(pool.map(send, range(8)))
    assert sorted(numbers) == list(range(1, 9))


@pytest.mark.django_db(transaction=True)
def test_concurrent_retries_with_same_key_create_one_message():
    conversation = make_conversation()
    pk = conversation.pk

    def send(_):
        try:
            from conversations.models import Conversation

            target = Conversation.objects.get(pk=pk)
            message, created = append_message(
                target, sender_type="customer", content="same", idempotency_key="dup"
            )
            return message.pk, created
        finally:
            connection.close()

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(send, range(6)))
    assert len({pk_ for pk_, _ in results}) == 1
    assert sum(1 for _, created in results if created) == 1
