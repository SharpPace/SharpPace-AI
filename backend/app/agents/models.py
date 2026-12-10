"""Agent and AgentVersion models (Tasks 4.01–4.03).

Tenant isolation for the two cross-model relationships (AgentVersion.agent and
Agent.active_version) is enforced at the DATABASE level by composite foreign keys
added in the migrations (OB-2); the single-column Django relations below set
db_constraint=False so only the composite FK guards the DB. clean()/save() checks
remain as defence-in-depth and for friendly error messages, but they are NOT the
integrity boundary — bulk and raw writes are caught by the composite FK.
"""

import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import CheckConstraint, Q, UniqueConstraint

from core.tenancy import TenantOwnedModel


class Agent(TenantOwnedModel):
    class AgentType(models.TextChoices):
        SUPPORT = "support", "Customer support"

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PUBLISHED = "published", "Published"
        PAUSED = "paused", "Paused"
        ARCHIVED = "archived", "Archived"

    public_id = models.UUIDField(unique=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True, default="")
    agent_type = models.CharField(
        max_length=32, choices=AgentType.choices, default=AgentType.SUPPORT
    )
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.DRAFT)
    config_version = models.PositiveIntegerField(default=1)
    active_version = models.ForeignKey(
        "agents.AgentVersion",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="active_for",
        db_constraint=False,  # guarded by the composite FK (migration 0003)
    )
    model_config_ref = models.CharField(max_length=255, blank=True, default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="agents_created",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="agents_updated",
    )

    class Meta:
        ordering = ["name"]
        constraints = [
            UniqueConstraint(fields=["organisation", "name"], name="agent_name_per_org_unique"),
            # FK target for AgentVersion.agent composite FK:
            UniqueConstraint(fields=["organisation", "id"], name="agent_org_id_key"),
            CheckConstraint(
                condition=Q(status__in=["draft", "published", "paused", "archived"]),
                name="agent_status_valid",
            ),
            CheckConstraint(condition=Q(config_version__gte=1), name="agent_config_version_gte_1"),
        ]
        indexes = [
            models.Index(fields=["organisation", "status"], name="agent_org_status_idx"),
        ]

    def _validate_tenant_and_agent_consistency(self):
        if self.active_version_id is not None:
            av = self.active_version
            if av.organisation_id != self.organisation_id:
                raise ValidationError("Active version must belong to the same organisation.")
            if self.pk and av.agent_id != self.pk:
                raise ValidationError("Active version must belong to this agent.")

    def clean(self):
        super().clean()
        self._validate_tenant_and_agent_consistency()
        if (
            self.status in {self.Status.PUBLISHED, self.Status.PAUSED}
            and self.active_version_id is None
        ):
            raise ValidationError("A published or paused agent must have an active version.")

    def save(self, *args, **kwargs):
        self._validate_tenant_and_agent_consistency()
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class AgentVersion(TenantOwnedModel):
    """Immutable configuration snapshot of an Agent (Task 4.02)."""

    class PublicationStatus(models.TextChoices):
        DRAFT = "draft", "Draft"
        PUBLISHED = "published", "Published"
        ARCHIVED = "archived", "Archived"

    public_id = models.UUIDField(unique=True, default=uuid.uuid4, editable=False)
    agent = models.ForeignKey(
        "agents.Agent",
        on_delete=models.CASCADE,
        related_name="versions",
        db_constraint=False,  # guarded by the composite FK (migration 0002)
    )
    version_number = models.PositiveIntegerField()
    configuration = models.JSONField(default=dict, blank=True)
    publication_status = models.CharField(
        max_length=16, choices=PublicationStatus.choices, default=PublicationStatus.DRAFT
    )
    published_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="agent_versions_created",
    )

    class Meta:
        ordering = ["agent", "-version_number"]
        constraints = [
            UniqueConstraint(
                fields=["organisation", "agent", "version_number"],
                name="agent_version_number_unique",
            ),
            # FK target for Agent.active_version composite FK:
            UniqueConstraint(
                fields=["organisation", "agent", "id"], name="agent_version_org_agent_id_key"
            ),
            CheckConstraint(
                condition=Q(publication_status__in=["draft", "published", "archived"]),
                name="agent_version_status_valid",
            ),
            CheckConstraint(condition=Q(version_number__gte=1), name="agent_version_number_gte_1"),
        ]
        indexes = [
            models.Index(fields=["organisation", "agent"], name="agent_version_org_agent_idx"),
        ]

    def _validate_tenant_consistency(self):
        if self.agent_id is not None and self.agent.organisation_id != self.organisation_id:
            raise ValidationError("AgentVersion must belong to the same organisation as its Agent.")

    def _validate_immutability(self):
        if self._state.adding or not self.pk:
            return
        previous = AgentVersion.objects.filter(pk=self.pk).first()
        if previous is None or previous.publication_status == self.PublicationStatus.DRAFT:
            return
        if self.publication_status == self.PublicationStatus.DRAFT:
            raise ValidationError("A published or archived agent version cannot return to draft.")
        frozen = ("configuration", "version_number", "agent_id", "organisation_id", "published_at")
        if any(getattr(previous, f) != getattr(self, f) for f in frozen):
            raise ValidationError(
                "Published/archived agent versions are immutable; create a new draft."
            )
        if (
            previous.publication_status == self.PublicationStatus.ARCHIVED
            and self.publication_status != self.PublicationStatus.ARCHIVED
        ):
            raise ValidationError("An archived agent version cannot be unarchived.")

    def clean(self):
        super().clean()
        self._validate_tenant_consistency()
        self._validate_immutability()

    def save(self, *args, **kwargs):
        self._validate_tenant_consistency()
        self._validate_immutability()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"agent:{self.agent_id} v{self.version_number}"
