"""Audit records (Tasks 2.09, 3.06). Identifiers and short codes only — never secrets."""

import uuid

from django.conf import settings
from django.db import models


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
