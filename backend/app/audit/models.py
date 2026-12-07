"""Audit records (Task 2.09). Sign-in events for now.

Each row holds identifiers, an outcome and a short code only. Append-only
enforcement is a follow-up task (guide 13).
"""

from django.conf import settings
from django.db import models


class AuditEvent(models.Model):
    """One audited event. `reason` holds a short error code, never a credential or message body."""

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
