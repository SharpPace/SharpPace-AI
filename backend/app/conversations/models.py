"""Conversation-domain models (Tasks 4.08-4.10, Phase 9).

Organisation, agent and membership references use string FKs only: a domain app
may not import another domain app's models (core/tests/test_app_structure.py).
"""

import uuid

from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import CheckConstraint, Q, UniqueConstraint
from django.db.models.functions import Length
from django.db.models.lookups import LessThanOrEqual

from core.tenancy import TenantOwnedModel


class CustomerRecord(TenantOwnedModel):
    """Minimum support identity of one shopper (Task 4.10, PRD 11.4).

    Anonymous widget visitors are identified only by a SHA-256 digest of their
    visitor token. Email and display name are optional and collected only when
    needed. `(organisation, id)` is unique so later models can reference this
    table with an OB-2 composite foreign key.
    """

    public_id = models.UUIDField(unique=True, default=uuid.uuid4, editable=False)
    visitor_token_hash = models.CharField(max_length=64, blank=True, default="")
    display_name = models.CharField(max_length=255, blank=True, default="")
    email = models.EmailField(blank=True, default="")
    # Nullable by spec: NULL means "no external ref", distinct from an empty string.
    external_customer_ref = models.CharField(max_length=255, null=True, blank=True)  # noqa: DJ001
    retention_until = models.DateTimeField(null=True, blank=True)
    anonymised_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            UniqueConstraint(fields=["organisation", "id"], name="customer_org_id_key"),
            UniqueConstraint(
                fields=["organisation", "visitor_token_hash"],
                condition=~Q(visitor_token_hash=""),
                name="customer_org_visitor_unique",
            ),
            CheckConstraint(
                condition=Q(visitor_token_hash="") | Q(visitor_token_hash__regex=r"^[0-9a-f]{64}$"),  # noqa: S106 - lookup name, not a password
                name="customer_visitor_hash_format",
            ),
        ]
        indexes = [
            models.Index(fields=["organisation", "email"], name="customer_org_email_idx"),
            models.Index(fields=["organisation", "retention_until"], name="customer_org_ret_idx"),
        ]

    def save(self, *args, **kwargs):
        self.email = (self.email or "").strip().lower()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"CustomerRecord {self.public_id}"


class Conversation(TenantOwnedModel):
    """One shopper conversation (Task 4.08, PRD 8.3 and 12.1).

    `agent`, `customer` and `assigned_to` use `db_constraint=False`; the OB-2
    composite foreign keys in migration 0002 guard them in the database.
    An AI reply alone never resolves a conversation: `resolved_at` needs a real
    resolution signal, and `inactive_closed` is never counted as resolved.
    """

    # The assigned RBAC scope filters conversations on this field (permissions.services.apply_scope).
    SCOPE_ASSIGNED_FIELD = "assigned_to"

    class Channel(models.TextChoices):
        WIDGET = "widget", "Widget"

    class Status(models.TextChoices):
        OPEN_AI = "open_ai", "Open (AI)"
        ESCALATED = "escalated", "Escalated"
        HUMAN_ACTIVE = "human_active", "Human active"
        RESOLVED = "resolved", "Resolved"
        CLOSED = "closed", "Closed"

    class HandlingMode(models.TextChoices):
        AI_ONLY = "ai_only", "AI only"
        HUMAN_ASSISTED = "human_assisted", "Human assisted"
        HUMAN_ONLY = "human_only", "Human only"

    class ResolutionSignal(models.TextChoices):
        NONE = "none", "None"
        CUSTOMER_CONFIRMED = "customer_confirmed", "Customer confirmed"
        STAFF_RESOLVED = "staff_resolved", "Staff resolved"
        VERIFIED_COMPLETION = "verified_completion", "Verified completion"
        INACTIVE_CLOSED = "inactive_closed", "Closed after inactivity"

    public_id = models.UUIDField(unique=True, default=uuid.uuid4, editable=False)
    agent = models.ForeignKey(
        "agents.Agent",
        on_delete=models.PROTECT,
        related_name="conversations",
        db_constraint=False,
    )
    customer = models.ForeignKey(
        "conversations.CustomerRecord",
        on_delete=models.PROTECT,
        related_name="conversations",
        db_constraint=False,
    )
    channel = models.CharField(max_length=16, choices=Channel.choices, default=Channel.WIDGET)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.OPEN_AI)
    ai_paused = models.BooleanField(default=False)
    handling_mode = models.CharField(
        max_length=16, choices=HandlingMode.choices, default=HandlingMode.AI_ONLY
    )
    assigned_to = models.ForeignKey(
        "organisations.OrganisationMembership",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="assigned_conversations",
        db_constraint=False,
    )
    resolution_signal = models.CharField(
        max_length=24, choices=ResolutionSignal.choices, default=ResolutionSignal.NONE
    )
    resolved_at = models.DateTimeField(null=True, blank=True)
    last_message_at = models.DateTimeField(null=True, blank=True)
    retention_until = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-last_message_at", "-created_at"]
        constraints = [
            UniqueConstraint(fields=["organisation", "id"], name="conversation_org_id_key"),
            CheckConstraint(
                condition=Q(
                    status__in=["open_ai", "escalated", "human_active", "resolved", "closed"]
                ),
                name="conversation_status_valid",
            ),
            CheckConstraint(
                condition=Q(handling_mode__in=["ai_only", "human_assisted", "human_only"]),
                name="conversation_handling_valid",
            ),
            CheckConstraint(
                condition=Q(
                    resolution_signal__in=[
                        "none",
                        "customer_confirmed",
                        "staff_resolved",
                        "verified_completion",
                        "inactive_closed",
                    ]
                ),
                name="conversation_signal_valid",
            ),
            CheckConstraint(condition=Q(channel__in=["widget"]), name="conversation_channel_valid"),
            CheckConstraint(
                condition=Q(resolved_at__isnull=True)
                | ~Q(resolution_signal__in=["none", "inactive_closed"]),
                name="conversation_no_resolve_without_signal",
            ),
            CheckConstraint(
                condition=~Q(status="resolved") | ~Q(resolution_signal="none"),
                name="conversation_resolved_needs_signal",
            ),
            CheckConstraint(
                condition=~Q(status__in=["escalated", "human_active"]) | Q(ai_paused=True),
                name="conversation_paused_when_escalated",
            ),
        ]
        indexes = [
            models.Index(fields=["organisation", "status"], name="conv_org_status_idx"),
            models.Index(fields=["organisation", "assigned_to"], name="conv_org_assignee_idx"),
            models.Index(fields=["organisation", "customer"], name="conv_org_customer_idx"),
            models.Index(fields=["organisation", "-last_message_at"], name="conv_org_lastmsg_idx"),
        ]

    def _validate_tenant_consistency(self):
        for name in ("agent", "customer", "assigned_to"):
            if getattr(self, f"{name}_id") is None:
                continue
            if getattr(self, name).organisation_id != self.organisation_id:
                raise ValidationError(f"Conversation {name} must belong to the same organisation.")

    def clean(self):
        super().clean()
        self._validate_tenant_consistency()

    def save(self, *args, **kwargs):
        self._validate_tenant_consistency()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"Conversation {self.public_id}"


MESSAGE_MAX_LENGTH = 10_000


class Message(TenantOwnedModel):
    """One message in a conversation (Task 4.09, PRD 12.1 and 14).

    Content is untrusted plain text. AI messages carry execution lineage so a
    later multi-agent handoff needs no schema change; citations hold customer-safe
    fields only (display title and fetch time). `sequence_number` is allocated by
    `services.append_message` under a row lock on the conversation.
    """

    class SenderType(models.TextChoices):
        CUSTOMER = "customer", "Customer"
        AGENT = "agent", "Agent"
        STAFF = "staff", "Staff"
        SYSTEM = "system", "System"

    class DeliveryStatus(models.TextChoices):
        PENDING = "pending", "Pending"
        SENT = "sent", "Sent"
        FAILED = "failed", "Failed"

    class AnswerStatus(models.TextChoices):
        CITED = "cited", "Cited"
        PARTIAL = "partial", "Partial"
        NO_SOURCE = "no_source", "No source"

    class AiExecutionStatus(models.TextChoices):
        SUCCEEDED = "succeeded", "Succeeded"
        ESCALATED = "escalated", "Escalated"
        FAILED = "failed", "Failed"

    public_id = models.UUIDField(unique=True, default=uuid.uuid4, editable=False)
    conversation = models.ForeignKey(
        "conversations.Conversation",
        on_delete=models.CASCADE,
        related_name="messages",
        db_constraint=False,
    )
    sequence_number = models.PositiveIntegerField()
    sender_type = models.CharField(max_length=16, choices=SenderType.choices)
    sender_membership = models.ForeignKey(
        "organisations.OrganisationMembership",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="conversation_messages",
        db_constraint=False,
    )
    content = models.TextField(max_length=MESSAGE_MAX_LENGTH)
    delivery_status = models.CharField(
        max_length=16, choices=DeliveryStatus.choices, default=DeliveryStatus.SENT
    )
    correlation_id = models.CharField(max_length=64, blank=True, default="")
    root_execution_id = models.CharField(max_length=64, blank=True, default="")
    agent_id = models.CharField(max_length=64, blank=True, default="")
    agent_version = models.CharField(max_length=32, blank=True, default="")
    # NULL means "not an AI answer" / "no AI execution", so both stay nullable.
    answer_status = models.CharField(  # noqa: DJ001
        max_length=16, choices=AnswerStatus.choices, null=True, blank=True
    )
    citations = models.JSONField(default=list, blank=True)
    response_latency_ms = models.PositiveIntegerField(null=True, blank=True)
    ai_execution_status = models.CharField(  # noqa: DJ001
        max_length=16, choices=AiExecutionStatus.choices, null=True, blank=True
    )
    idempotency_key = models.CharField(max_length=128, blank=True, default="")

    class Meta:
        ordering = ["conversation_id", "sequence_number"]
        constraints = [
            UniqueConstraint(fields=["organisation", "id"], name="message_org_id_key"),
            UniqueConstraint(
                fields=["conversation", "sequence_number"], name="message_conv_seq_unique"
            ),
            UniqueConstraint(
                fields=["conversation", "idempotency_key"],
                condition=~Q(idempotency_key=""),
                name="message_conv_idem_unique",
            ),
            CheckConstraint(condition=Q(sequence_number__gte=1), name="message_seq_positive"),
            CheckConstraint(
                condition=Q(sender_type__in=["customer", "agent", "staff", "system"]),
                name="message_sender_valid",
            ),
            CheckConstraint(
                condition=Q(delivery_status__in=["pending", "sent", "failed"]),
                name="message_delivery_valid",
            ),
            CheckConstraint(
                condition=Q(answer_status__isnull=True)
                | Q(answer_status__in=["cited", "partial", "no_source"]),
                name="message_answer_status_valid",
            ),
            CheckConstraint(
                condition=Q(ai_execution_status__isnull=True)
                | Q(ai_execution_status__in=["succeeded", "escalated", "failed"]),
                name="message_ai_status_valid",
            ),
            CheckConstraint(
                condition=(Q(sender_type="staff") & Q(sender_membership__isnull=False))
                | (~Q(sender_type="staff") & Q(sender_membership__isnull=True)),
                name="message_staff_has_membership",
            ),
            CheckConstraint(
                condition=Q(answer_status__isnull=True) | Q(sender_type="agent"),
                name="message_answer_status_agent_only",
            ),
            CheckConstraint(condition=~Q(content=""), name="message_content_present"),
            CheckConstraint(
                condition=LessThanOrEqual(Length("content"), MESSAGE_MAX_LENGTH),
                name="message_content_max_length",
            ),
        ]
        indexes = [
            models.Index(fields=["organisation", "conversation"], name="msg_org_conv_idx"),
            models.Index(fields=["organisation", "created_at"], name="msg_org_created_idx"),
        ]

    def _validate_tenant_consistency(self):
        for name in ("conversation", "sender_membership"):
            if getattr(self, f"{name}_id") is None:
                continue
            if getattr(self, name).organisation_id != self.organisation_id:
                raise ValidationError(f"Message {name} must belong to the same organisation.")

    def clean(self):
        super().clean()
        self._validate_tenant_consistency()

    def save(self, *args, **kwargs):
        self._validate_tenant_consistency()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"Message {self.public_id}"


class WidgetConfig(TenantOwnedModel):
    """Public widget settings of one agent (Task 9.05).

    `widget_key` is a public, rotatable identifier (not a secret): it only selects
    the agent. Access is gated by the exact Origin allowlist and a signed,
    conversation-bound session token. `agent` uses `db_constraint=False`; migration
    0006 adds the OB-2 composite foreign key.
    """

    public_id = models.UUIDField(unique=True, default=uuid.uuid4, editable=False)
    agent = models.ForeignKey(
        "agents.Agent",
        on_delete=models.PROTECT,
        related_name="widget_configs",
        db_constraint=False,
    )
    widget_key = models.CharField(max_length=64, unique=True)
    allowed_origins = models.JSONField(default=list)
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [
            UniqueConstraint(fields=["organisation", "agent"], name="widget_org_agent_unique"),
        ]

    def _validate_tenant_consistency(self):
        if self.agent.organisation_id != self.organisation_id:
            raise ValidationError("Widget agent must belong to the same organisation.")

    def clean(self):
        super().clean()
        self._validate_tenant_consistency()

    def save(self, *args, **kwargs):
        self._validate_tenant_consistency()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"WidgetConfig {self.public_id}"
