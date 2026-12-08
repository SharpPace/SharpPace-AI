"""Platform-level administrative capabilities (Task 3.08)."""

PLATFORM_VIEW = "platform.view"
PLATFORM_MANAGE_TENANTS = "platform.manage_tenants"
PLATFORM_EMERGENCY_ACCESS = "platform.emergency_access"

PLATFORM_CAPABILITIES = frozenset(
    {PLATFORM_VIEW, PLATFORM_MANAGE_TENANTS, PLATFORM_EMERGENCY_ACCESS}
)
_STAFF_CAPABILITIES = frozenset({PLATFORM_VIEW})


def is_platform_admin(user):
    return bool(getattr(user, "is_authenticated", False) and getattr(user, "is_staff", False))


def has_platform_capability(user, capability):
    if capability not in PLATFORM_CAPABILITIES or not is_platform_admin(user):
        return False
    if getattr(user, "is_superuser", False):
        return True
    return capability in _STAFF_CAPABILITIES
