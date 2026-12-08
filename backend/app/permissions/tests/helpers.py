"""Shared permission test helpers (Task 3.07 onward).

Plain functions, not fixtures, so any permissions test module can import them.
Tests in other domain apps must not import this module: they use their own helper
built on `apps.get_model` (see `organisations/tests/helpers.py`).
"""

import uuid

from permissions.models import (
    MembershipRole,
    PermissionDefinition,
    RolePermissionGrant,
    TenantRole,
)


def filler_role(org):
    """A throwaway tenant role for rows that only need a valid role foreign key."""
    role_key = f"filler-{uuid.uuid4().hex[:12]}"
    return TenantRole.objects.create(organisation=org, name=role_key, role_key=role_key)


def grant_scope(org, membership, permission_key, scope, granted_by=None):
    """Give `membership` one role carrying `permission_key` at `scope`. Returns its assignment."""
    role_key = f"scoped-{uuid.uuid4().hex[:12]}"
    role = TenantRole.objects.create(organisation=org, name=role_key, role_key=role_key)
    RolePermissionGrant.objects.create(
        organisation=org,
        role=role,
        permission=PermissionDefinition.objects.get(permission_key=permission_key),
        data_scope=scope,
    )
    return MembershipRole.objects.create(
        organisation=org, membership=membership, role=role, granted_by=granted_by
    )
