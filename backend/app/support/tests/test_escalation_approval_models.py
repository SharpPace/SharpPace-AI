"""Task 4.12 — HumanEscalation and ApprovalRequest model tests (Phase 9).

Written before the implementation (RED first). Source: phase_9_conversation_and_human_support_revised.md,
Task 4.12, and Phase 8 Tasks 8.08 and 8.10 (ticket and approval sinks).

Decisions these tests encode:

HumanEscalation
- HE1: inherits `TenantOwnedModel`; `public_id` unique UUID.
- HE2: `reason` uncertain/sensitive/unauthorised/failed/customer_request/approval_required;
  `priority` low/normal/high/urgent (default normal); `status` open/assigned/
  in_progress/resolved/reopened (default open). Invalid values are refused by the database.
- HE3: `resolved_at` is required for `resolved` and refused for every other status;
  `assigned` needs `assigned_to`.
- HE4: at most one active (not resolved) escalation per conversation (project
  addition so retries and repeated requests do not duplicate).
- HE5: `history` is an append-only list of transition entries. `save()` refuses a
  change that removes, reorders or edits earlier entries, or a non-list value.
  (QuerySet.update bypasses save(); a database trigger is a later hardening step.)
- HE6: OB-2: conversation, ticket and assigned_to are in the same organisation
  (ValidationError; composite FKs in the database). A ticket on the escalation
  must belong to the same conversation when it has one.
- HE7: `context_summary` is at most 2,000 characters.

ApprovalRequest
- AR1: inherits `TenantOwnedModel`; `public_id` unique UUID; status pending/
  approved/rejected/expired (default pending).
- AR2: `args_sha256` is 64 lower-case hex characters (so raw arguments cannot be stored).
- AR3: pending has no decider or decision time; approved/rejected need both;
  expired has no decider.
- AR4: at most one pending request per (organisation, conversation, tool_name,
  args_sha256) (project addition so sink retries are idempotent).
- AR5: OB-2: conversation, escalation and decided_by are in the same organisation
  (ValidationError; composite FKs in the database); the escalation must be for the
  same conversation.
- AR6: `operation_summary` is non-empty and at most 500 characters.
"""

import hashlib
from datetime import timedelta

import pytest
from django.core.exceptions import ValidationError
from django.db import DataError, IntegrityError, transaction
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
from support.models import ApprovalRequest, HumanEscalation, SupportTicket

DIGEST = hashlib.sha256(b"args").hexdigest()


def _esc(conversation, **extra):
    extra.setdefault("reason", "uncertain")
    return HumanEscalation.objects.create(
        organisation=conversation.organisation, conversation=conversation, **extra
    )


def _approval(conversation, **extra):
    extra.setdefault("tool_name", "issue_refund")
    extra.setdefault("operation_summary", "Refund order 123")
    extra.setdefault("args_sha256", DIGEST)
    extra.setdefault("expires_at", timezone.now() + timedelta(days=1))
    return ApprovalRequest.objects.create(
        organisation=conversation.organisation, conversation=conversation, **extra
    )


def _constraint(model, name):
    for constraint in model._meta.constraints:
        if constraint.name == name:
            return constraint
    raise AssertionError(f"constraint {name!r} is missing from {model.__name__}.Meta")


def _conversation():
    return make_conversation(make_org())


# =========================== HumanEscalation ==================================


@pytest.mark.unit
def test_escalation_inherits_tenant_owned_base():
    assert HumanEscalation._meta.app_label == "support"
    assert issubclass(HumanEscalation, TenantOwnedModel)
    assert issubclass(HumanEscalation, BaseModel)
    assert isinstance(HumanEscalation._default_manager, TenantManager)
    field = HumanEscalation._meta.get_field("public_id")
    assert field.unique is True and field.editable is False


@pytest.mark.unit
@pytest.mark.parametrize("name", ["ticket", "assigned_to", "resolved_at"])
def test_escalation_nullable_fields(name):
    assert HumanEscalation._meta.get_field(name).null is True


@pytest.mark.unit
@pytest.mark.parametrize("name", ["conversation", "ticket", "assigned_to"])
def test_escalation_references_skip_single_column_db_constraint(name):
    assert HumanEscalation._meta.get_field(name).db_constraint is False


@pytest.mark.unit
def test_escalation_declares_constraints():
    assert _constraint(HumanEscalation, "escalation_org_id_key").fields == ("organisation", "id")
    assert isinstance(
        _constraint(HumanEscalation, "escalation_one_active_per_conversation"), UniqueConstraint
    )
    for name in (
        "escalation_reason_valid",
        "escalation_priority_valid",
        "escalation_status_valid",
        "escalation_resolved_has_timestamp",
        "escalation_unresolved_has_no_timestamp",
        "escalation_assigned_has_assignee",
        "escalation_context_max_length",
    ):
        assert isinstance(_constraint(HumanEscalation, name), CheckConstraint)


@pytest.mark.django_db
def test_escalation_defaults():
    escalation = _esc(_conversation())
    assert escalation.status == "open"
    assert escalation.priority == "normal"
    assert escalation.history == []
    assert escalation.context_summary == ""
    assert escalation.ticket is None
    assert escalation.assigned_to is None
    assert escalation.resolved_at is None


@pytest.mark.django_db
def test_escalation_str_has_no_context():
    escalation = _esc(_conversation(), context_summary="customer card ending 4242")
    assert "4242" not in str(escalation)


@pytest.mark.django_db
@pytest.mark.parametrize(
    "field,value", [("reason", "bogus"), ("priority", "bogus"), ("status", "bogus")]
)
def test_escalation_invalid_choices_refused_by_database(field, value):
    conversation = _conversation()
    with pytest.raises(IntegrityError), transaction.atomic():
        HumanEscalation.objects.bulk_create(
            [
                HumanEscalation(
                    organisation=conversation.organisation,
                    conversation=conversation,
                    **({"reason": "uncertain"} | {field: value}),
                )
            ]
        )


@pytest.mark.django_db
def test_escalation_resolved_requires_resolved_at():
    with pytest.raises(IntegrityError), transaction.atomic():
        _esc(_conversation(), status="resolved")


@pytest.mark.django_db
def test_escalation_resolved_with_timestamp_allowed():
    assert _esc(_conversation(), status="resolved", resolved_at=timezone.now()).resolved_at


@pytest.mark.django_db
@pytest.mark.parametrize("status", ["open", "in_progress", "reopened"])
def test_escalation_unresolved_must_not_have_resolved_at(status):
    with pytest.raises(IntegrityError), transaction.atomic():
        _esc(_conversation(), status=status, resolved_at=timezone.now())


@pytest.mark.django_db
def test_escalation_assigned_status_needs_assignee():
    conversation = _conversation()
    with pytest.raises(IntegrityError), transaction.atomic():
        _esc(conversation, status="assigned")
    staff = make_membership(conversation.organisation)
    assert _esc(conversation, status="assigned", assigned_to=staff).assigned_to == staff


@pytest.mark.django_db
@pytest.mark.parametrize("active", ["open", "in_progress", "reopened"])
def test_only_one_active_escalation_per_conversation(active):
    conversation = _conversation()
    _esc(conversation, status=active)
    with pytest.raises(IntegrityError), transaction.atomic():
        _esc(conversation)


@pytest.mark.django_db
def test_new_escalation_allowed_after_previous_is_resolved():
    conversation = _conversation()
    _esc(conversation, status="resolved", resolved_at=timezone.now())
    _esc(conversation)


@pytest.mark.django_db
def test_escalations_in_different_conversations_are_independent():
    org = make_org()
    _esc(make_conversation(org))
    _esc(make_conversation(org))


@pytest.mark.django_db
def test_context_summary_bounded():
    conversation = _conversation()
    _esc(conversation, status="resolved", resolved_at=timezone.now(), context_summary="a" * 2000)
    with pytest.raises((IntegrityError, DataError)), transaction.atomic():
        _esc(conversation, context_summary="a" * 2001)


# --- history is append-only -------------------------------------------------


def _entry(to, note=""):
    return {"at": "2026-12-11T10:00:00Z", "from": "open", "to": to, "by": None, "note": note}


@pytest.mark.django_db
def test_history_can_be_appended():
    escalation = _esc(_conversation())
    escalation.history = [*escalation.history, _entry("assigned")]
    escalation.save()
    escalation.history = [*escalation.history, _entry("in_progress")]
    escalation.save()
    escalation.refresh_from_db()
    assert [e["to"] for e in escalation.history] == ["assigned", "in_progress"]


@pytest.mark.django_db
def test_history_entries_cannot_be_removed():
    escalation = _esc(_conversation(), history=[_entry("assigned")])
    escalation.history = []
    with pytest.raises(ValidationError):
        escalation.save()


@pytest.mark.django_db
def test_history_entries_cannot_be_edited():
    escalation = _esc(_conversation(), history=[_entry("assigned", note="original")])
    escalation.history = [_entry("assigned", note="rewritten")]
    with pytest.raises(ValidationError):
        escalation.save()


@pytest.mark.django_db
def test_history_entries_cannot_be_reordered():
    escalation = _esc(_conversation(), history=[_entry("assigned"), _entry("in_progress")])
    escalation.history = [_entry("in_progress"), _entry("assigned")]
    with pytest.raises(ValidationError):
        escalation.save()


@pytest.mark.django_db
@pytest.mark.parametrize("bad", [{}, "text", None, 5])
def test_history_must_be_a_list(bad):
    escalation = _esc(_conversation())
    escalation.history = bad
    with pytest.raises(ValidationError):
        escalation.save()


@pytest.mark.django_db
def test_other_updates_do_not_touch_history_rules():
    escalation = _esc(_conversation(), history=[_entry("assigned")])
    escalation.priority = "high"
    escalation.save()
    escalation.refresh_from_db()
    assert escalation.priority == "high"
    assert len(escalation.history) == 1


# --- tenant consistency -----------------------------------------------------


def _foreign_escalation_ref(reference):
    other = make_org()
    if reference == "conversation":
        return make_conversation(other)
    if reference == "assigned_to":
        return make_membership(other)
    conversation = make_conversation(other)
    return SupportTicket.objects.create(
        organisation=other, customer=conversation.customer, ticket_number=1, summary="x"
    )


@pytest.mark.django_db
@pytest.mark.parametrize("reference", ["conversation", "ticket", "assigned_to"])
def test_escalation_cross_tenant_reference_refused_by_save_and_clean(reference):
    org = make_org()
    kwargs = {"conversation": make_conversation(org)}
    kwargs[reference] = _foreign_escalation_ref(reference)
    with pytest.raises(ValidationError):
        HumanEscalation.objects.create(organisation=org, reason="uncertain", **kwargs)
    with pytest.raises(ValidationError):
        HumanEscalation(organisation=org, reason="uncertain", **kwargs).clean()


@pytest.mark.django_db
@pytest.mark.parametrize("reference", ["conversation", "ticket", "assigned_to"])
def test_escalation_cross_tenant_reference_refused_by_database(reference):
    org = make_org()
    kwargs = {"conversation": make_conversation(org)}
    kwargs[reference] = _foreign_escalation_ref(reference)
    with pytest.raises(IntegrityError), transaction.atomic():
        HumanEscalation.objects.bulk_create(
            [HumanEscalation(organisation=org, reason="uncertain", **kwargs)]
        )


@pytest.mark.django_db
def test_escalation_ticket_must_belong_to_same_conversation():
    org = make_org()
    customer = make_customer(org)
    conversation = make_conversation(org, customer)
    other_conversation = make_conversation(org, customer)
    ticket = SupportTicket.objects.create(
        organisation=org,
        customer=customer,
        conversation=other_conversation,
        ticket_number=1,
        summary="x",
    )
    with pytest.raises(ValidationError):
        _esc(conversation, ticket=ticket)


@pytest.mark.django_db
def test_escalation_accepts_ticket_for_same_conversation_or_without_conversation():
    org = make_org()
    customer = make_customer(org)
    conversation = make_conversation(org, customer)
    same = SupportTicket.objects.create(
        organisation=org,
        customer=customer,
        conversation=conversation,
        ticket_number=1,
        summary="x",
    )
    assert _esc(conversation, ticket=same).ticket == same
    loose = SupportTicket.objects.create(
        organisation=org, customer=customer, ticket_number=2, summary="y"
    )
    assert _esc(make_conversation(org, customer), ticket=loose).ticket == loose


# ============================ ApprovalRequest =================================


@pytest.mark.unit
def test_approval_inherits_tenant_owned_base():
    assert issubclass(ApprovalRequest, TenantOwnedModel)
    assert issubclass(ApprovalRequest, BaseModel)
    assert isinstance(ApprovalRequest._default_manager, TenantManager)
    field = ApprovalRequest._meta.get_field("public_id")
    assert field.unique is True and field.editable is False


@pytest.mark.unit
@pytest.mark.parametrize("name", ["escalation", "decided_by", "decided_at"])
def test_approval_nullable_fields(name):
    assert ApprovalRequest._meta.get_field(name).null is True


@pytest.mark.unit
@pytest.mark.parametrize("name", ["conversation", "escalation", "decided_by"])
def test_approval_references_skip_single_column_db_constraint(name):
    assert ApprovalRequest._meta.get_field(name).db_constraint is False


@pytest.mark.unit
def test_approval_declares_constraints():
    assert _constraint(ApprovalRequest, "approval_org_id_key").fields == ("organisation", "id")
    assert isinstance(
        _constraint(ApprovalRequest, "approval_one_pending_per_action"), UniqueConstraint
    )
    for name in (
        "approval_status_valid",
        "approval_args_digest_format",
        "approval_pending_undecided",
        "approval_decided_complete",
        "approval_expired_undecided",
        "approval_summary_present",
        "approval_summary_max_length",
    ):
        assert isinstance(_constraint(ApprovalRequest, name), CheckConstraint)


@pytest.mark.django_db
def test_approval_defaults():
    approval = _approval(_conversation())
    assert approval.status == "pending"
    assert approval.decision_notes == ""
    assert approval.root_execution_id == ""
    assert approval.decided_by is None
    assert approval.decided_at is None


@pytest.mark.django_db
def test_approval_str_has_no_summary():
    approval = _approval(_conversation(), operation_summary="Refund 99 GBP to card 4242")
    assert "4242" not in str(approval)


@pytest.mark.django_db
@pytest.mark.parametrize("bad", ["short", "G" * 64, "A" * 64, "a" * 63, "a" * 65])
def test_approval_args_digest_format_enforced(bad):
    conversation = _conversation()
    with pytest.raises((IntegrityError, DataError)), transaction.atomic():
        ApprovalRequest.objects.bulk_create(
            [
                ApprovalRequest(
                    organisation=conversation.organisation,
                    conversation=conversation,
                    tool_name="t",
                    operation_summary="x",
                    args_sha256=bad,
                    expires_at=timezone.now(),
                )
            ]
        )


@pytest.mark.django_db
def test_approval_invalid_status_refused_by_database():
    conversation = _conversation()
    with pytest.raises(IntegrityError), transaction.atomic():
        ApprovalRequest.objects.bulk_create(
            [
                ApprovalRequest(
                    organisation=conversation.organisation,
                    conversation=conversation,
                    tool_name="t",
                    operation_summary="x",
                    args_sha256=DIGEST,
                    status="bogus",
                    expires_at=timezone.now(),
                )
            ]
        )


@pytest.mark.django_db
def test_approval_pending_must_not_have_decision():
    conversation = _conversation()
    staff = make_membership(conversation.organisation)
    with pytest.raises(IntegrityError), transaction.atomic():
        _approval(conversation, decided_by=staff)
    with pytest.raises(IntegrityError), transaction.atomic():
        _approval(conversation, decided_at=timezone.now())


@pytest.mark.django_db
@pytest.mark.parametrize("status", ["approved", "rejected"])
def test_approval_decision_needs_decider_and_time(status):
    conversation = _conversation()
    staff = make_membership(conversation.organisation)
    with pytest.raises(IntegrityError), transaction.atomic():
        _approval(conversation, status=status)
    with pytest.raises(IntegrityError), transaction.atomic():
        _approval(conversation, status=status, decided_by=staff)
    with pytest.raises(IntegrityError), transaction.atomic():
        _approval(conversation, status=status, decided_at=timezone.now())
    approval = _approval(conversation, status=status, decided_by=staff, decided_at=timezone.now())
    assert approval.decided_by == staff


@pytest.mark.django_db
def test_approval_expired_has_no_decider():
    conversation = _conversation()
    staff = make_membership(conversation.organisation)
    with pytest.raises(IntegrityError), transaction.atomic():
        _approval(conversation, status="expired", decided_by=staff, decided_at=timezone.now())
    assert _approval(conversation, status="expired").status == "expired"


@pytest.mark.django_db
def test_only_one_pending_approval_per_action():
    conversation = _conversation()
    _approval(conversation)
    with pytest.raises(IntegrityError), transaction.atomic():
        _approval(conversation)


@pytest.mark.django_db
def test_pending_uniqueness_is_per_tool_args_and_conversation():
    org = make_org()
    conversation = make_conversation(org)
    _approval(conversation)
    _approval(conversation, tool_name="cancel_order")
    _approval(conversation, args_sha256=hashlib.sha256(b"other").hexdigest())
    _approval(make_conversation(org))


@pytest.mark.django_db
def test_new_pending_allowed_once_previous_is_decided():
    conversation = _conversation()
    staff = make_membership(conversation.organisation)
    _approval(conversation, status="rejected", decided_by=staff, decided_at=timezone.now())
    _approval(conversation)


@pytest.mark.django_db
def test_approval_summary_present_and_bounded():
    conversation = _conversation()
    with pytest.raises(IntegrityError), transaction.atomic():
        _approval(conversation, operation_summary="")
    _approval(conversation, operation_summary="a" * 500)
    with pytest.raises((IntegrityError, DataError)), transaction.atomic():
        _approval(conversation, tool_name="other", operation_summary="a" * 501)


@pytest.mark.django_db
def test_approval_can_link_to_escalation_of_same_conversation():
    conversation = _conversation()
    escalation = _esc(conversation, reason="approval_required")
    assert _approval(conversation, escalation=escalation).escalation == escalation


@pytest.mark.django_db
def test_approval_escalation_must_be_for_same_conversation():
    org = make_org()
    escalation = _esc(make_conversation(org))
    with pytest.raises(ValidationError):
        _approval(make_conversation(org), escalation=escalation)


def _foreign_approval_ref(reference):
    other = make_org()
    if reference == "conversation":
        return make_conversation(other)
    if reference == "decided_by":
        return make_membership(other)
    return _esc(make_conversation(other))


@pytest.mark.django_db
@pytest.mark.parametrize("reference", ["conversation", "escalation", "decided_by"])
def test_approval_cross_tenant_reference_refused_by_save_and_clean(reference):
    org = make_org()
    kwargs = {"conversation": make_conversation(org)}
    kwargs[reference] = _foreign_approval_ref(reference)
    if reference == "decided_by":
        kwargs |= {"status": "approved", "decided_at": timezone.now()}
    base = {
        "tool_name": "t",
        "operation_summary": "x",
        "args_sha256": DIGEST,
        "expires_at": timezone.now(),
    }
    with pytest.raises(ValidationError):
        ApprovalRequest.objects.create(organisation=org, **base, **kwargs)
    with pytest.raises(ValidationError):
        ApprovalRequest(organisation=org, **base, **kwargs).clean()


@pytest.mark.django_db
@pytest.mark.parametrize("reference", ["conversation", "escalation", "decided_by"])
def test_approval_cross_tenant_reference_refused_by_database(reference):
    org = make_org()
    kwargs = {"conversation": make_conversation(org)}
    kwargs[reference] = _foreign_approval_ref(reference)
    if reference == "decided_by":
        kwargs |= {"status": "approved", "decided_at": timezone.now()}
    with pytest.raises(IntegrityError), transaction.atomic():
        ApprovalRequest.objects.bulk_create(
            [
                ApprovalRequest(
                    organisation=org,
                    tool_name="t",
                    operation_summary="x",
                    args_sha256=DIGEST,
                    expires_at=timezone.now(),
                    **kwargs,
                )
            ]
        )
