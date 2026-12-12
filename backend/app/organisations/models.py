"""Organisation, membership and invitation models (Tasks 3.01, 3.02, 3.03)."""

import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import CheckConstraint, Q, UniqueConstraint
from django.db.models.functions import Lower
from django.utils import timezone

from core.models import BaseModel
from user.models import normalize_email


class Organisation(BaseModel):
    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        SUSPENDED = "suspended", "Suspended"
        CLOSED = "closed", "Closed"

    public_id = models.UUIDField(unique=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=255)
    slug = models.SlugField(max_length=64)
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.ACTIVE,
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="organisations_created",
    )

    class Meta:
        ordering = ["name"]
        constraints = [
            UniqueConstraint(Lower("slug"), name="organisation_slug_ci_unique"),
            CheckConstraint(
                condition=Q(status__in=["active", "suspended", "closed"]),
                name="organisation_status_valid",
            ),
        ]
        indexes = [
            models.Index(fields=["status"], name="organisation_status_idx"),
        ]

    def __str__(self):
        return self.name


class OrganisationMembership(BaseModel):
    """A user's durable membership in one organisation (the tenant)."""

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        SUSPENDED = "suspended", "Suspended"
        REVOKED = "revoked", "Revoked"
        EXPIRED = "expired", "Expired"

    # Supports `own` scope on member list queries (Task 3.07/3.14).
    SCOPE_OWN_FIELD = "pk"

    public_id = models.UUIDField(unique=True, default=uuid.uuid4, editable=False)
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.ACTIVE,
    )
    joined_at = models.DateTimeField(null=True, blank=True)
    authorization_version = models.PositiveIntegerField(default=1)
    organisation = models.ForeignKey(
        Organisation,
        on_delete=models.CASCADE,
        related_name="memberships",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="organisation_memberships",
    )

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            UniqueConstraint(
                fields=["organisation", "user"],
                name="organisation_membership_unique",
            ),
            # FK target for Conversation.assigned_to composite FK (OB-2, Task 4.08).
            UniqueConstraint(fields=["organisation", "id"], name="org_membership_org_id_key"),
            CheckConstraint(
                condition=Q(status__in=["active", "suspended", "revoked", "expired"]),
                name="organisation_membership_status_valid",
            ),
        ]
        indexes = [
            models.Index(
                fields=["organisation", "status"],
                name="org_membership_org_status_idx",
            ),
        ]

    def __str__(self):
        return f"{self.user} in {self.organisation}"

    @property
    def is_active(self):
        return self.status == self.Status.ACTIVE


class OrganisationInvitation(BaseModel):
    """A pending invitation for one email address to join one organisation.

    Stores only the SHA-256 digest of a single-use token; the raw token is
    returned once by the service and never persisted or logged.
    """

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        ACCEPTED = "accepted", "Accepted"
        REVOKED = "revoked", "Revoked"
        EXPIRED = "expired", "Expired"

    public_id = models.UUIDField(unique=True, default=uuid.uuid4, editable=False)
    invited_email = models.EmailField(max_length=254)
    token_hash = models.CharField(max_length=64, unique=True)
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.PENDING,
    )
    expires_at = models.DateTimeField()
    accepted_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    organisation = models.ForeignKey(
        Organisation,
        on_delete=models.CASCADE,
        related_name="invitations",
    )
    inviter = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="organisation_invitations_sent",
    )

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            UniqueConstraint(
                Lower("invited_email"),
                "organisation",
                condition=Q(status="pending"),
                name="organisation_invitation_pending_unique",
            ),
            CheckConstraint(
                condition=Q(status__in=["pending", "accepted", "revoked", "expired"]),
                name="organisation_invitation_status_valid",
            ),
        ]
        indexes = [
            models.Index(
                fields=["organisation", "status"],
                name="org_invitation_org_status_idx",
            ),
        ]

    def save(self, *args, **kwargs):
        self.invited_email = normalize_email(self.invited_email)
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.invited_email} to {self.organisation}"


class OrganisationOwnership(BaseModel):
    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        ENDED = "ended", "Ended"

    public_id = models.UUIDField(unique=True, default=uuid.uuid4, editable=False)
    organisation = models.ForeignKey(
        Organisation,
        on_delete=models.CASCADE,
        related_name="ownerships",
    )
    membership = models.ForeignKey(
        OrganisationMembership,
        on_delete=models.PROTECT,
        related_name="ownerships",
    )
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.ACTIVE)
    started_at = models.DateTimeField(default=timezone.now)
    ended_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-started_at"]
        constraints = [
            UniqueConstraint(
                fields=["organisation", "membership"],
                condition=Q(status="active"),
                name="organisation_ownership_active_unique",
            ),
            CheckConstraint(
                condition=Q(status__in=["active", "ended"]),
                name="organisation_ownership_status_valid",
            ),
        ]

    def clean(self):
        if self.membership_id and self.membership.organisation_id != self.organisation_id:
            raise ValidationError("Ownership membership must belong to the same organisation.")

    def __str__(self):
        return f"owner {self.membership_id} of {self.organisation_id}"
