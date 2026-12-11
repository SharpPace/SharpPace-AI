"""Reusable DRF permission classes (Task 3.11)."""

from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import BasePermission

from core import authorization


class IsActiveMember(BasePermission):
    message = "You are not an active member of this organisation."

    def has_permission(self, request, view):
        return getattr(request, "membership", None) is not None


class HasTenantPermission(IsActiveMember):
    permission_key = None
    message = "You do not have permission to perform this action."

    def _key(self, view):
        return getattr(view, "permission_key", None) or self.permission_key

    def has_permission(self, request, view):
        if not super().has_permission(request, view):
            return False
        return authorization.has_tenant_permission(
            membership=request.membership, permission_key=self._key(view)
        )

    def has_object_permission(self, request, view, obj):
        return authorization.has_tenant_permission(
            membership=request.membership, permission_key=self._key(view), obj=obj
        )


def require_permission(permission_key):
    """Return a HasTenantPermission subclass bound to a validated catalogue key."""
    authorization.validate_permission_key(permission_key)
    name = "HasTenantPermission_" + permission_key.replace(".", "_")
    return type(name, (HasTenantPermission,), {"permission_key": permission_key})


def ensure_permission(request, permission_key, obj=None):
    """Per-operation check for views whose key depends on the request body.

    Call it once without `obj` (before the lookup, so a missing permission is 403
    whatever the id) and once with the scoped object found. Raises PermissionDenied.
    """
    if not authorization.has_tenant_permission(
        membership=request.membership, permission_key=permission_key, obj=obj
    ):
        raise PermissionDenied(HasTenantPermission.message)


class HasPlatformCapability(BasePermission):
    capability = None
    message = "You do not have the required platform capability."

    def has_permission(self, request, view):
        capability = getattr(view, "platform_capability", None) or self.capability
        return authorization.has_platform_capability(getattr(request, "user", None), capability)
