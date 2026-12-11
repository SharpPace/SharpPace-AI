"""Support-domain models (Tasks 4.11-4.12, Phase 9).

References to conversations, customers and memberships use string FKs only: a
domain app may not import another domain app's models. Their tenant consistency
is guarded in the database by the OB-2 composite FKs in migration 0002.
"""

import uuid

from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import CheckConstraint, Q, UniqueConstraint
from django.db.models.functions import Length
from django.db.models.lookups import LessThanOrEqual

from core.tenancy import TenantOwnedModel

SUMMARY_MAX_LENGTH = 2000
CONTEXT_MAX_LENGTH = 2000
OPERATION_SUMMARY_MAX_LENGTH = 500
OPEN_STATUSES = ("open", "in_progress")


class TicketSequence(TenantOwnedModel):
    """Per-organisation counter behind `SupportTicket.ticket_number`.

    One row per organisation. `services.create_ticket` locks it with
    `select_for_update()` so numbers are sequential and gap-free.
    """

    last_number = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            UniqueConstraint(fields=["organisation"], name="ticket_sequence_org_unique"),
        ]

    def __str__(self):
        return f"TicketSequence {self.organisation_id}: {self.last_number}"


class SupportTicket(TenantOwnedModel):
    """A human follow-up ticket (Task 4.11, PRD 8.3).

    At most one open AI-created ticket exists per conversation (Phase 8 Task
    8.08), enforced by a partial unique index.
    """

    # The assigned RBAC scope filters tickets on this field (permissions.services.apply_scope).
    SCOPE_ASSIGNED_FIELD = "assigned_to"

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        IN_PROGRESS = "in_progress", "In progress"
        WAITING_CUSTOMER = "waiting_customer", "Waiting for customer"
        RESOLVED = "resolved", "Resolved"
        CLOSED = "closed", "Closed"

    class Priority(models.TextChoices):
        LOW = "low", "Low"
        NORMAL = "normal", "Normal"
        HIGH = "high", "High"
        URGENT = "urgent", "Urgent"

    class Source(models.TextChoices):
        AI = "ai", "AI agent"
        STAFF = "staff", "Staff"

    public_id = models.UUIDField(unique=True, default=uuid.uuid4, editable=False)
    ticket_number = models.PositiveIntegerField()
    conversation = models.ForeignKey(
        "conversations.Conversation",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="tickets",
        db_constraint=False,
    )
    customer = models.ForeignKey(
        "conversations.CustomerRecord",
        on_delete=models.PROTECT,
        related_name="tickets",
        db_constraint=False,
    )
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.OPEN)
    priority = models.CharField(max_length=16, choices=Priority.choices, default=Priority.NORMAL)
    source = models.CharField(max_length=16, choices=Source.choices, default=Source.STAFF)
    category = models.CharField(max_length=64, null=True, blank=True)  # noqa: DJ001 - NULL = uncategorised
    assigned_to = models.ForeignKey(
        "organisations.OrganisationMembership",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="assigned_tickets",
        db_constraint=False,
    )
    summary = models.TextField(max_length=SUMMARY_MAX_LENGTH)
    resolution_notes = models.TextField(blank=True, default="")
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-ticket_number"]
        constraints = [
            UniqueConstraint(fields=["organisation", "id"], name="ticket_org_id_key"),
            UniqueConstraint(
                fields=["organisation", "ticket_number"], name="ticket_org_number_unique"
            ),
            UniqueConstraint(
                fields=["organisation", "conversation"],
                condition=Q(source="ai", status__in=list(OPEN_STATUSES)),
                name="ticket_one_open_ai_per_conversation",
            ),
            CheckConstraint(condition=Q(ticket_number__gte=1), name="ticket_number_positive"),
            CheckConstraint(
                condition=Q(
                    status__in=["open", "in_progress", "waiting_customer", "resolved", "closed"]
                ),
                name="ticket_status_valid",
            ),
            CheckConstraint(
                condition=Q(priority__in=["low", "normal", "high", "urgent"]),
                name="ticket_priority_valid",
            ),
            CheckConstraint(condition=Q(source__in=["ai", "staff"]), name="ticket_source_valid"),
            CheckConstraint(
                condition=~Q(status="resolved") | Q(resolved_at__isnull=False),
                name="ticket_resolved_has_timestamp",
            ),
            CheckConstraint(
                condition=Q(resolved_at__isnull=True) | Q(status__in=["resolved", "closed"]),
                name="ticket_open_has_no_resolved_at",
            ),
            CheckConstraint(condition=~Q(summary=""), name="ticket_summary_present"),
            CheckConstraint(
                condition=LessThanOrEqual(Length("summary"), SUMMARY_MAX_LENGTH),
                name="ticket_summary_max_length",
            ),
        ]
        indexes = [
            models.Index(fields=["organisation", "status"], name="ticket_org_status_idx"),
            models.Index(fields=["organisation", "assigned_to"], name="ticket_org_assignee_idx"),
            models.Index(fields=["organisation", "conversation"], name="ticket_org_conv_idx"),
        ]

    def _validate_tenant_consistency(self):
        for name in ("conversation", "customer", "assigned_to"):
            if getattr(self, f"{name}_id") is None:
                continue
            if getattr(self, name).organisation_id != self.organisation_id:
                raise ValidationError(f"Ticket {name} must belong to the same organisation.")
        if self.conversation_id is not None and self.conversation.customer_id != self.customer_id:
            raise ValidationError("Ticket customer must be the conversation's customer.")

    def clean(self):
        super().clean()
        self._validate_tenant_consistency()

    def save(self, *args, **kwargs):
        self._validate_tenant_consistency()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"Ticket #{self.ticket_number} ({self.public_id})"


class HumanEscalation(TenantOwnedModel):
    """A handover of a conversation to staff (Task 4.12, PRD 10).

    `history` is an append-only audit log of state transitions; `save()` refuses
    any change that rewrites earlier entries. (`QuerySet.update` bypasses
    `save()`; a database trigger is a later hardening step.) At most one active
    escalation exists per conversation so retries do not duplicate it.
    """

    # The assigned RBAC scope filters escalations on this field (permissions.services.apply_scope).
    SCOPE_ASSIGNED_FIELD = "assigned_to"

    class Reason(models.TextChoices):
        UNCERTAIN = "uncertain", "Uncertain"
        SENSITIVE = "sensitive", "Sensitive"
        UNAUTHORISED = "unauthorised", "Unauthorised"
        FAILED = "failed", "Failed"
        CUSTOMER_REQUEST = "customer_request", "Customer request"
        APPROVAL_REQUIRED = "approval_required", "Approval required"

    class Priority(models.TextChoices):
        LOW = "low", "Low"
        NORMAL = "normal", "Normal"
        HIGH = "high", "High"
        URGENT = "urgent", "Urgent"

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        ASSIGNED = "assigned", "Assigned"
        IN_PROGRESS = "in_progress", "In progress"
        RESOLVED = "resolved", "Resolved"
        REOPENED = "reopened", "Reopened"

    public_id = models.UUIDField(unique=True, default=uuid.uuid4, editable=False)
    conversation = models.ForeignKey(
        "conversations.Conversation",
        on_delete=models.PROTECT,
        related_name="escalations",
        db_constraint=False,
    )
    ticket = models.ForeignKey(
        "support.SupportTicket",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="escalations",
        db_constraint=False,
    )
    reason = models.CharField(max_length=24, choices=Reason.choices)
    priority = models.CharField(max_length=16, choices=Priority.choices, default=Priority.NORMAL)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.OPEN)
    assigned_to = models.ForeignKey(
        "organisations.OrganisationMembership",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="assigned_escalations",
        db_constraint=False,
    )
    context_summary = models.TextField(blank=True, default="", max_length=CONTEXT_MAX_LENGTH)
    history = models.JSONField(default=list, blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            UniqueConstraint(fields=["organisation", "id"], name="escalation_org_id_key"),
            UniqueConstraint(
                fields=["organisation", "conversation"],
                condition=Q(status__in=["open", "assigned", "in_progress", "reopened"]),
                name="escalation_one_active_per_conversation",
            ),
            CheckConstraint(
                condition=Q(
                    reason__in=[
                        "uncertain",
                        "sensitive",
                        "unauthorised",
                        "failed",
                        "customer_request",
                        "approval_required",
                    ]
                ),
                name="escalation_reason_valid",
            ),
            CheckConstraint(
                condition=Q(priority__in=["low", "normal", "high", "urgent"]),
                name="escalation_priority_valid",
            ),
            CheckConstraint(
                condition=Q(status__in=["open", "assigned", "in_progress", "resolved", "reopened"]),
                name="escalation_status_valid",
            ),
            CheckConstraint(
                condition=~Q(status="resolved") | Q(resolved_at__isnull=False),
                name="escalation_resolved_has_timestamp",
            ),
            CheckConstraint(
                condition=Q(status="resolved") | Q(resolved_at__isnull=True),
                name="escalation_unresolved_has_no_timestamp",
            ),
            CheckConstraint(
                condition=~Q(status="assigned") | Q(assigned_to__isnull=False),
                name="escalation_assigned_has_assignee",
            ),
            CheckConstraint(
                condition=LessThanOrEqual(Length("context_summary"), CONTEXT_MAX_LENGTH),
                name="escalation_context_max_length",
            ),
        ]
        indexes = [
            models.Index(fields=["organisation", "status"], name="esc_org_status_idx"),
            models.Index(fields=["organisation", "assigned_to"], name="esc_org_assignee_idx"),
            models.Index(fields=["organisation", "conversation"], name="esc_org_conv_idx"),
        ]

    def _validate_tenant_consistency(self):
        for name in ("conversation", "ticket", "assigned_to"):
            if getattr(self, f"{name}_id") is None:
                continue
            if getattr(self, name).organisation_id != self.organisation_id:
                raise ValidationError(f"Escalation {name} must belong to the same organisation.")
        if (
            self.ticket_id is not None
            and self.ticket.conversation_id is not None
            and self.ticket.conversation_id != self.conversation_id
        ):
            raise ValidationError("Escalation ticket must belong to the same conversation.")

    def _validate_history_is_append_only(self, update_fields):
        if not isinstance(self.history, list):
            raise ValidationError("History must be a list.")
        if self.pk is None or (update_fields is not None and "history" not in update_fields):
            return
        stored = (
            type(self)._base_manager.filter(pk=self.pk).values_list("history", flat=True).first()
        )
        if stored and self.history[: len(stored)] != stored:
            raise ValidationError("History is append-only.")

    def clean(self):
        super().clean()
        self._validate_tenant_consistency()

    def save(self, *args, **kwargs):
        self._validate_tenant_consistency()
        self._validate_history_is_append_only(kwargs.get("update_fields"))
        super().save(*args, **kwargs)

    def __str__(self):
        return f"Escalation {self.public_id}"


class ApprovalRequest(TenantOwnedModel):
    """A pending human decision on a blocked write tool (Task 4.12, Phase 8 Task 8.10).

    Stores a SHA-256 digest of the arguments, never the arguments. Approving a
    request records the decision and audit trail only; it does not run the tool.
    """

    # Assigned scope follows the escalation the request belongs to.
    SCOPE_ASSIGNED_FIELD = "escalation__assigned_to"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        EXPIRED = "expired", "Expired"

    public_id = models.UUIDField(unique=True, default=uuid.uuid4, editable=False)
    conversation = models.ForeignKey(
        "conversations.Conversation",
        on_delete=models.PROTECT,
        related_name="approval_requests",
        db_constraint=False,
    )
    escalation = models.ForeignKey(
        "support.HumanEscalation",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="approval_requests",
        db_constraint=False,
    )
    tool_name = models.CharField(max_length=64)
    operation_summary = models.TextField(max_length=OPERATION_SUMMARY_MAX_LENGTH)
    args_sha256 = models.CharField(max_length=64)
    root_execution_id = models.CharField(max_length=64, blank=True, default="")
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING)
    decided_by = models.ForeignKey(
        "organisations.OrganisationMembership",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="approval_decisions",
        db_constraint=False,
    )
    decision_notes = models.TextField(blank=True, default="")
    expires_at = models.DateTimeField()
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            UniqueConstraint(fields=["organisation", "id"], name="approval_org_id_key"),
            UniqueConstraint(
                fields=["organisation", "conversation", "tool_name", "args_sha256"],
                condition=Q(status="pending"),
                name="approval_one_pending_per_action",
            ),
            CheckConstraint(
                condition=Q(status__in=["pending", "approved", "rejected", "expired"]),
                name="approval_status_valid",
            ),
            CheckConstraint(
                condition=Q(args_sha256__regex=r"^[0-9a-f]{64}$"),
                name="approval_args_digest_format",
            ),
            CheckConstraint(
                condition=~Q(status="pending")
                | (Q(decided_by__isnull=True) & Q(decided_at__isnull=True)),
                name="approval_pending_undecided",
            ),
            CheckConstraint(
                condition=~Q(status__in=["approved", "rejected"])
                | (Q(decided_by__isnull=False) & Q(decided_at__isnull=False)),
                name="approval_decided_complete",
            ),
            CheckConstraint(
                condition=~Q(status="expired") | Q(decided_by__isnull=True),
                name="approval_expired_undecided",
            ),
            CheckConstraint(condition=~Q(operation_summary=""), name="approval_summary_present"),
            CheckConstraint(
                condition=LessThanOrEqual(
                    Length("operation_summary"), OPERATION_SUMMARY_MAX_LENGTH
                ),
                name="approval_summary_max_length",
            ),
        ]
        indexes = [
            models.Index(fields=["organisation", "status"], name="appr_org_status_idx"),
            models.Index(fields=["organisation", "conversation"], name="appr_org_conv_idx"),
        ]

    def _validate_tenant_consistency(self):
        for name in ("conversation", "escalation", "decided_by"):
            if getattr(self, f"{name}_id") is None:
                continue
            if getattr(self, name).organisation_id != self.organisation_id:
                raise ValidationError(f"Approval {name} must belong to the same organisation.")
        if (
            self.escalation_id is not None
            and self.escalation.conversation_id != self.conversation_id
        ):
            raise ValidationError("Approval escalation must be for the same conversation.")

    def clean(self):
        super().clean()
        self._validate_tenant_consistency()

    def save(self, *args, **kwargs):
        self._validate_tenant_consistency()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"ApprovalRequest {self.public_id}"
