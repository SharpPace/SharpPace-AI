"""IntegrationConnection model (Task 4.13).

A connection holds the non-secret configuration and an opaque ``credential_ref`` that
points into the secret store (Task 8.11). The credentials themselves are never stored in
this table, so no column here can hold a raw secret.
"""

import uuid

from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import CheckConstraint, Q, UniqueConstraint

from core.tenancy import TenantOwnedModel


class IntegrationConnection(TenantOwnedModel):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending validation"
        CONNECTED = "connected", "Connected"
        ERROR = "error", "Error"
        DISCONNECTED = "disconnected", "Disconnected"

    public_id = models.UUIDField(unique=True, default=uuid.uuid4, editable=False)
    integration_type = models.CharField(max_length=40)
    name = models.CharField(max_length=255)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING)
    config = models.JSONField(default=dict, blank=True)
    credential_ref = models.CharField(max_length=255, blank=True, default="")
    credential_version = models.IntegerField(default=0)
    last_validated_at = models.DateTimeField(null=True, blank=True)
    last_successful_sync_at = models.DateTimeField(null=True, blank=True)
    last_error_code = models.CharField(max_length=40, blank=True, default="")
    last_error_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["integration_type", "name"]
        constraints = [
            # One live connection per type per organisation (MVP: one store per platform).
            UniqueConstraint(
                fields=["organisation", "integration_type"],
                condition=~Q(status="disconnected"),
                name="integration_one_live_per_type",
            ),
            # FK target for later tenant-checked references (Task 8.09).
            UniqueConstraint(fields=["organisation", "id"], name="integration_org_id_key"),
            CheckConstraint(
                condition=Q(status__in=["pending", "connected", "error", "disconnected"]),
                name="integration_status_valid",
            ),
            CheckConstraint(
                condition=Q(credential_version__gte=0), name="integration_credential_version_gte_0"
            ),
        ]
        indexes = [
            models.Index(fields=["organisation", "status"], name="integration_org_status_idx"),
        ]

    def clean(self):
        super().clean()
        if not isinstance(self.config, dict):
            raise ValidationError({"config": "Configuration must be a JSON object."})
        if self.credential_version < 0:
            raise ValidationError({"credential_version": "Cannot be negative."})

    def __str__(self):
        return f"{self.integration_type}: {self.name} ({self.status})"
