"""Authorization facade (Task 3.11). All domain imports are lazy (PW2)."""


def validate_permission_key(permission_key):
    from permissions.catalogue import PERMISSION_KEYS  # noqa: PLC0415

    if permission_key not in PERMISSION_KEYS:
        raise ValueError(f"Unknown permission key: {permission_key!r}")


def has_tenant_permission(*, membership, permission_key, obj=None):
    from permissions.services import has_tenant_permission as _f  # noqa: PLC0415

    return _f(membership=membership, permission_key=permission_key, obj=obj)


def filter_queryset_by_scope(*, membership, permission_key, queryset):
    from permissions.services import apply_scope as _f  # noqa: PLC0415

    return _f(membership=membership, permission_key=permission_key, queryset=queryset)


def get_effective_permissions(membership):
    from permissions.services import get_effective_permissions as _f  # noqa: PLC0415

    return _f(membership)


def get_capability_document(membership):
    from permissions.services import get_capability_document as _f  # noqa: PLC0415

    return _f(membership)


def has_platform_capability(user, capability):
    from permissions.platform import has_platform_capability as _f  # noqa: PLC0415

    return _f(user, capability)


# --- Phase 5 (Tasks 5.02 to 5.04): role and membership facades -----------------------


def tenant_roles_queryset():
    from permissions.models import TenantRole  # noqa: PLC0415

    return TenantRole.objects.all()


def instantiate_system_roles(organisation):
    from permissions.services import instantiate_system_roles as _f  # noqa: PLC0415

    return _f(organisation)


def assign_role(**kwargs):
    from permissions.services import assign_role as _f  # noqa: PLC0415

    return _f(**kwargs)


def revoke_role(**kwargs):
    from permissions.services import revoke_role as _f  # noqa: PLC0415

    return _f(**kwargs)
