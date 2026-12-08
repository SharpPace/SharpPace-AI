"""Authorization models (Tasks 3.04–3.06)."""

import uuid

from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import CheckConstraint, Q, UniqueConstraint
from django.db.models.functions import Lower

from core.models import BaseModel
from permissions.scopes import Scope


class PermissionDefinition(BaseModel):
    """One platform permission. Global and immutable to tenants (rbac-design 9)."""

    class Risk(models.TextChoices):
        LOW = "low", "Low"
        MEDIUM = "medium", "Medium"
        HIGH = "high", "High"

    public_id = models.UUIDField(unique=True, default=uuid.uuid4, editable=False)
    permission_key = models.CharField(max_length=100, unique=True)
    resource = models.CharField(max_length=50)
    action = models.CharField(max_length=50)
    description = models.CharField(max_length=255, blank=True)
    risk_level = models.CharField(max_length=8, choices=Risk.choices, default=Risk.LOW)
    is_sensitive = models.BooleanField(default=False)
    is_delegable = models.BooleanField(default=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["permission_key"]
        constraints = [
            CheckConstraint(
                condition=Q(risk_level__in=["low", "medium", "high"]),
                name="permission_definition_risk_valid",
            ),
        ]
        indexes = [
            models.Index(fields=["resource"], name="permission_resource_idx"),
        ]

    def __str__(self):
        return self.permission_key


class TenantRole(BaseModel):
    """A tenant-owned role. System roles are template instances (is_system=True)."""

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        ARCHIVED = "archived", "Archived"

    public_id = models.UUIDField(unique=True, default=uuid.uuid4, editable=False)
    organisation = models.ForeignKey(
        "organisations.Organisation",
        on_delete=models.CASCADE,
        related_name="roles",
    )
    name = models.CharField(max_length=100)
    role_key = models.SlugField(max_length=64)
    description = models.CharField(max_length=255, blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.ACTIVE)
    is_system = models.BooleanField(default=False)
    version = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ["role_key"]
        constraints = [
            UniqueConstraint(
                Lower("role_key"),
                "organisation",
                name="tenant_role_org_key_unique",
            ),
            CheckConstraint(
                condition=Q(status__in=["active", "archived"]),
                name="tenant_role_status_valid",
            ),
        ]
        indexes = [
            models.Index(fields=["organisation", "status"], name="tenant_role_org_status_idx"),
        ]

    def __str__(self):
        return f"{self.name} ({self.organisation_id})"


class RolePermissionGrant(BaseModel):
    """One (role, permission, scope) grant inside a tenant (allow-only, PW6)."""

    public_id = models.UUIDField(unique=True, default=uuid.uuid4, editable=False)
    organisation = models.ForeignKey(
        "organisations.Organisation",
        on_delete=models.CASCADE,
        related_name="role_grants",
    )
    role = models.ForeignKey(
        TenantRole,
        on_delete=models.CASCADE,
        related_name="grants",
    )
    permission = models.ForeignKey(
        PermissionDefinition,
        on_delete=models.PROTECT,
        related_name="grants",
    )
    data_scope = models.CharField(max_length=16, choices=Scope.choices, default=Scope.TENANT)

    class Meta:
        ordering = ["role", "permission"]
        constraints = [
            UniqueConstraint(
                fields=["organisation", "role", "permission", "data_scope"],
                name="role_permission_grant_unique",
            ),
            CheckConstraint(
                condition=Q(data_scope__in=["tenant", "team", "assigned", "own"]),
                name="role_permission_grant_scope_valid",
            ),
        ]
        indexes = [
            models.Index(fields=["organisation", "role"], name="role_grant_org_role_idx"),
        ]

    def clean(self):
        if (
            self.role_id
            and self.organisation_id
            and self.role.organisation_id != self.organisation_id
        ):
            raise ValidationError("Role must belong to the same organisation as the grant.")

    def __str__(self):
        return f"{self.role_id}:{self.permission_id}:{self.data_scope}"


class _AssignmentStatus(models.TextChoices):
    ACTIVE = "active", "Active"
    REVOKED = "revoked", "Revoked"


class MembershipRole(BaseModel):
    Status = _AssignmentStatus

    public_id = models.UUIDField(unique=True, default=uuid.uuid4, editable=False)
    organisation = models.ForeignKey(
        "organisations.Organisation",
        on_delete=models.CASCADE,
        related_name="membership_roles",
    )
    membership = models.ForeignKey(
        "organisations.OrganisationMembership",
        on_delete=models.CASCADE,
        related_name="role_assignments",
    )
    role = models.ForeignKey(
        TenantRole,
        on_delete=models.CASCADE,
        related_name="membership_assignments",
    )
    granted_by = models.ForeignKey(
        "organisations.OrganisationMembership",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="membership_roles_granted",
    )
    status = models.CharField(
        max_length=16, choices=_AssignmentStatus.choices, default=_AssignmentStatus.ACTIVE
    )

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            UniqueConstraint(
                fields=["organisation", "membership", "role"],
                condition=Q(status="active"),
                name="membership_role_active_unique",
            ),
            CheckConstraint(
                condition=Q(status__in=["active", "revoked"]),
                name="membership_role_status_valid",
            ),
        ]
        indexes = [
            models.Index(fields=["organisation", "membership"], name="membership_role_org_mem_idx"),
        ]

    def clean(self):
        if self.membership_id and self.membership.organisation_id != self.organisation_id:
            raise ValidationError("Membership must belong to the same organisation.")
        if self.role_id and self.role.organisation_id != self.organisation_id:
            raise ValidationError("Role must belong to the same organisation.")

    def __str__(self):
        return f"{self.membership_id}:{self.role_id}"


class TenantGroup(BaseModel):
    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        ARCHIVED = "archived", "Archived"

    public_id = models.UUIDField(unique=True, default=uuid.uuid4, editable=False)
    organisation = models.ForeignKey(
        "organisations.Organisation",
        on_delete=models.CASCADE,
        related_name="groups",
    )
    name = models.CharField(max_length=100)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.ACTIVE)

    class Meta:
        ordering = ["name"]
        constraints = [
            UniqueConstraint(
                Lower("name"),
                "organisation",
                condition=Q(status="active"),
                name="tenant_group_active_name_unique",
            ),
            CheckConstraint(
                condition=Q(status__in=["active", "archived"]),
                name="tenant_group_status_valid",
            ),
        ]

    def __str__(self):
        return f"{self.name} ({self.organisation_id})"


class GroupMembership(BaseModel):
    public_id = models.UUIDField(unique=True, default=uuid.uuid4, editable=False)
    organisation = models.ForeignKey(
        "organisations.Organisation",
        on_delete=models.CASCADE,
        related_name="group_memberships",
    )
    group = models.ForeignKey(
        TenantGroup,
        on_delete=models.CASCADE,
        related_name="memberships",
    )
    membership = models.ForeignKey(
        "organisations.OrganisationMembership",
        on_delete=models.CASCADE,
        related_name="group_memberships",
    )

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            UniqueConstraint(
                fields=["organisation", "group", "membership"],
                name="group_membership_unique",
            ),
        ]
        indexes = [
            models.Index(
                fields=["organisation", "membership"], name="group_membership_org_mem_idx"
            ),
        ]

    def clean(self):
        if self.group_id and self.group.organisation_id != self.organisation_id:
            raise ValidationError("Group must belong to the same organisation.")
        if self.membership_id and self.membership.organisation_id != self.organisation_id:
            raise ValidationError("Membership must belong to the same organisation.")

    def __str__(self):
        return f"{self.group_id}:{self.membership_id}"


class GroupRole(BaseModel):
    Status = _AssignmentStatus

    public_id = models.UUIDField(unique=True, default=uuid.uuid4, editable=False)
    organisation = models.ForeignKey(
        "organisations.Organisation",
        on_delete=models.CASCADE,
        related_name="group_roles",
    )
    group = models.ForeignKey(
        TenantGroup,
        on_delete=models.CASCADE,
        related_name="role_assignments",
    )
    role = models.ForeignKey(
        TenantRole,
        on_delete=models.CASCADE,
        related_name="group_assignments",
    )
    granted_by = models.ForeignKey(
        "organisations.OrganisationMembership",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="group_roles_granted",
    )
    status = models.CharField(
        max_length=16, choices=_AssignmentStatus.choices, default=_AssignmentStatus.ACTIVE
    )

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            UniqueConstraint(
                fields=["organisation", "group", "role"],
                condition=Q(status="active"),
                name="group_role_active_unique",
            ),
            CheckConstraint(
                condition=Q(status__in=["active", "revoked"]),
                name="group_role_status_valid",
            ),
        ]
        indexes = [
            models.Index(fields=["organisation", "group"], name="group_role_org_group_idx"),
        ]

    def clean(self):
        if self.group_id and self.group.organisation_id != self.organisation_id:
            raise ValidationError("Group must belong to the same organisation.")
        if self.role_id and self.role.organisation_id != self.organisation_id:
            raise ValidationError("Role must belong to the same organisation.")

    def __str__(self):
        return f"{self.group_id}:{self.role_id}"
