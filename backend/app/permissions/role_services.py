"""Role management services (Task 5.04).

Custom role creation, update and grant replacement. Assignment and revocation are in
permissions/services.py (3.06). Views reach these through core/authorization.py.
"""

from django.db import IntegrityError, transaction

from core.audit import record_authorization_event
from core.exceptions import DomainConflictError, DomainPermissionError, DomainValidationError
from permissions.catalogue import DELEGABLE_KEYS
from permissions.models import MembershipRole, PermissionDefinition, RolePermissionGrant, TenantRole
from permissions.scopes import Scope
from permissions.services import _bump_authorization_version, delegable_permission_keys

DUPLICATE_KEY_MESSAGE = "A role with that key already exists."
SYSTEM_ROLE_MESSAGE = "System roles cannot be edited."


@transaction.atomic
def create_custom_role(*, organisation, name, role_key, description="", actor_membership):
    """Create a non-system role. The key is unique per tenant, case-insensitively."""
    if TenantRole.objects.filter(organisation=organisation, role_key__iexact=role_key).exists():
        raise DomainConflictError(DUPLICATE_KEY_MESSAGE)
    try:
        with transaction.atomic():
            role = TenantRole.objects.create(
                organisation=organisation,
                name=name,
                role_key=role_key,
                description=description,
                is_system=False,
            )
    except IntegrityError:
        raise DomainConflictError(DUPLICATE_KEY_MESSAGE) from None
    record_authorization_event(
        event_type="role.created",
        organisation=organisation,
        actor_membership=actor_membership,
        target_type="role",
        target_ref=str(role.public_id),
        context={"role_key": role.role_key},
    )
    return role


@transaction.atomic
def update_custom_role(*, role, actor_membership, name=None, description=None):
    """Rename or redescribe a custom role. System roles are not editable (409)."""
    if role.is_system:
        raise DomainConflictError(SYSTEM_ROLE_MESSAGE)
    if name is not None:
        role.name = name
    if description is not None:
        role.description = description
    role.version += 1
    role.save(update_fields=["name", "description", "version", "updated_at"])
    record_authorization_event(
        event_type="role.updated",
        organisation=role.organisation,
        actor_membership=actor_membership,
        target_type="role",
        target_ref=str(role.public_id),
        context={"role_key": role.role_key},
    )
    return role


@transaction.atomic
def replace_role_permissions(*, role, permission_keys, actor_membership):
    """Replace the role's grant set with `permission_keys` (C-4).

    Order of checks: system role, unknown key (400), non-delegable key (403, for every
    caller), key the grantor does not hold or may not delegate (403).
    """
    if role.is_system:
        raise DomainConflictError(SYSTEM_ROLE_MESSAGE)

    requested = set(permission_keys)
    definitions = {
        definition.permission_key: definition
        for definition in PermissionDefinition.objects.filter(
            permission_key__in=requested, is_active=True
        )
    }
    unknown = requested - definitions.keys()
    if unknown:
        raise DomainValidationError(f"Unknown permission key: {sorted(unknown)[0]}.")
    if not requested <= DELEGABLE_KEYS:
        raise DomainPermissionError("A permission in this list cannot be delegated.")
    if not requested <= delegable_permission_keys(actor_membership):
        raise DomainPermissionError("You cannot grant permissions you do not hold.")

    RolePermissionGrant.objects.filter(role=role).delete()
    RolePermissionGrant.objects.bulk_create(
        [
            RolePermissionGrant(
                organisation=role.organisation,
                role=role,
                permission=definitions[key],
                data_scope=Scope.TENANT,
            )
            for key in sorted(requested)
        ]
    )
    role.version += 1
    role.save(update_fields=["version", "updated_at"])

    # C-8: effective grants changed, so cached capability documents must be invalidated.
    for assignment in MembershipRole.objects.filter(
        role=role, status=MembershipRole.Status.ACTIVE
    ).select_related("membership"):
        _bump_authorization_version(assignment.membership)

    record_authorization_event(
        event_type="role.permissions_replaced",
        organisation=role.organisation,
        actor_membership=actor_membership,
        target_type="role",
        target_ref=str(role.public_id),
        context={"role_key": role.role_key, "permission_count": len(requested)},
    )
    return role
