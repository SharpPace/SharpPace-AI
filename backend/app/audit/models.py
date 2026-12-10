"""Audit records (Tasks 2.09, 3.06). Identifiers and short codes only — never secrets."""

import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import CheckConstraint, Q


class AuditEvent(models.Model):
    OUTCOME_SUCCESS = "success"
    OUTCOME_FAILURE = "failure"
    OUTCOME_CHOICES = [
        (OUTCOME_SUCCESS, "Success"),
        (OUTCOME_FAILURE, "Failure"),
    ]

    occurred_at = models.DateTimeField(auto_now_add=True)
    event_type = models.CharField(max_length=64)
    outcome = models.CharField(max_length=16, choices=OUTCOME_CHOICES)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="audit_events",
    )
    reason = models.CharField(max_length=64, blank=True)

    class Meta:
        indexes = [models.Index(fields=["event_type", "occurred_at"])]
        ordering = ["-occurred_at"]

    def __str__(self):
        return f"{self.event_type}: {self.outcome}"


class AuthorizationAuditEvent(models.Model):
    """Append-only record of a tenant authorization change (rbac-design 7)."""

    public_id = models.UUIDField(unique=True, default=uuid.uuid4, editable=False)
    occurred_at = models.DateTimeField(auto_now_add=True)
    actor_type = models.CharField(max_length=16, default="member")
    event_type = models.CharField(max_length=64)
    target_type = models.CharField(max_length=64, blank=True)
    target_ref = models.CharField(max_length=64, blank=True)
    correlation_id = models.CharField(max_length=64, blank=True)
    context = models.JSONField(default=dict, blank=True)
    organisation = models.ForeignKey(
        "organisations.Organisation",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="authorization_audit_events",
    )
    actor_membership = models.ForeignKey(
        "organisations.OrganisationMembership",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="authorization_audit_events",
    )

    class Meta:
        ordering = ["-occurred_at"]
        indexes = [
            models.Index(fields=["organisation", "occurred_at"], name="authz_audit_org_time_idx"),
            models.Index(fields=["target_type", "target_ref"], name="authz_audit_target_idx"),
        ]

    def __str__(self):
        return f"{self.event_type} ({self.target_type}:{self.target_ref})"


class DomainAuditEventQuerySet(models.QuerySet):
    def update(self, *args, **kwargs):
        raise ValidationError("DomainAuditEvent is append-only; update() is not allowed.")

    def delete(self, *args, **kwargs):
        raise ValidationError("DomainAuditEvent is append-only; delete() is not allowed.")


class DomainAuditEvent(models.Model):
    """Append-only record of a material business action (ERD DOMAIN_AUDIT_EVENT).

    Parent identities are stored as IMMUTABLE VALUE SNAPSHOTS (plain integer
    columns, not FKs) so a later tenant/membership deletion never mutates an
    audit row (OD-4). Never stores raw PII, secrets, tokens or message bodies.
    Model/manager guards below are defence-in-depth; the authoritative append-only
    guarantee is a DB-role REVOKE UPDATE, DELETE, deferred to infra (OD-5, §8).
    """

    class ActorType(models.TextChoices):
        MEMBER = "member", "Member"
        AGENT = "agent", "Agent"
        SYSTEM = "system", "System"
        PLATFORM = "platform", "Platform"

    public_id = models.UUIDField(unique=True, default=uuid.uuid4, editable=False)
    occurred_at = models.DateTimeField(auto_now_add=True)
    actor_type = models.CharField(
        max_length=16, choices=ActorType.choices, default=ActorType.MEMBER
    )
    event_type = models.CharField(max_length=64)
    entity_type = models.CharField(max_length=64, blank=True)
    entity_ref = models.CharField(max_length=64, blank=True)
    correlation_id = models.CharField(max_length=64, blank=True)
    redacted_payload = models.JSONField(default=dict, blank=True)
    # Immutable value snapshots (no FK — see OD-4):
    organisation_id = models.BigIntegerField(null=True, blank=True)
    actor_membership_id = models.BigIntegerField(null=True, blank=True)
    actor_user_id = models.BigIntegerField(null=True, blank=True)

    objects = DomainAuditEventQuerySet.as_manager()

    class Meta:
        ordering = ["-occurred_at"]
        constraints = [
            CheckConstraint(
                condition=Q(actor_type__in=["member", "agent", "system", "platform"]),
                name="domain_audit_actor_type_valid",
            ),
        ]
        indexes = [
            models.Index(
                fields=["organisation_id", "occurred_at"], name="domain_audit_org_time_idx"
            ),
            models.Index(fields=["entity_type", "entity_ref"], name="domain_audit_entity_idx"),
        ]

    def __str__(self):
        return f"{self.event_type} ({self.entity_type}:{self.entity_ref})"

    def save(self, *args, **kwargs):
        if not self._state.adding and self.pk:
            raise ValidationError(
                "DomainAuditEvent is append-only; existing rows cannot be modified."
            )
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("DomainAuditEvent is append-only; rows cannot be deleted.")
