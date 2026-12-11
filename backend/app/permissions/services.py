"""Authorization services (Tasks 3.05–3.11)."""

from django.db import IntegrityError, transaction
from django.db.models import F, Q
from django.utils import timezone

from core.audit import record_authorization_event
from core.exceptions import (
    DomainConflictError,
    DomainPermissionError,
    DomainValidationError,
)
from permissions.catalogue import DELEGABLE_KEYS
from permissions.models import (
    GroupMembership,
    GroupRole,
    MembershipRole,
    PermissionDefinition,
    RolePermissionGrant,
    TenantGroup,
    TenantRole,
)
from permissions.roles import SYSTEM_ROLE_TEMPLATES
from permissions.scopes import Scope


@transaction.atomic
def instantiate_system_roles(organisation):
    """Create this tenant's system roles from the templates (R5). Idempotent."""
    permissions_by_key = {p.permission_key: p for p in PermissionDefinition.objects.all()}
    existing_keys = set(
        TenantRole.objects.filter(organisation=organisation).values_list("role_key", flat=True)
    )
    roles = []
    for role_key, template in SYSTEM_ROLE_TEMPLATES.items():
        if role_key in existing_keys:
            roles.append(TenantRole.objects.get(organisation=organisation, role_key=role_key))
            continue
        role = TenantRole.objects.create(
            organisation=organisation,
            name=template["name"],
            role_key=role_key,
            description=template["description"],
            is_system=True,
        )
        RolePermissionGrant.objects.bulk_create(
            [
                RolePermissionGrant(
                    organisation=organisation,
                    role=role,
                    permission=permissions_by_key[key],
                    data_scope=scope,
                )
                for key, scope in template["grants"].items()
            ]
        )
        roles.append(role)
    return roles


# --- 3.06: grant-reading engine + assignments + groups ----------------------


def _is_active_context(membership):
    """True only when both the membership and its organisation are active."""
    if membership is None or getattr(membership, "status", None) != "active":
        return False
    org = getattr(membership, "organisation", None)
    if org is not None and getattr(org, "status", None) != "active":
        return False
    return True


def _active_role_ids(membership):
    if not _is_active_context(membership):
        return set()
    org_id = membership.organisation_id
    direct = MembershipRole.objects.filter(
        organisation_id=org_id,
        membership=membership,
        status=MembershipRole.Status.ACTIVE,
        role__status=TenantRole.Status.ACTIVE,
    ).values_list("role_id", flat=True)
    group_ids = list(
        GroupMembership.objects.filter(
            organisation_id=org_id,
            membership=membership,
            group__status=TenantGroup.Status.ACTIVE,
        ).values_list("group_id", flat=True)
    )
    inherited = GroupRole.objects.filter(
        organisation_id=org_id,
        group_id__in=group_ids,
        status=GroupRole.Status.ACTIVE,
        role__status=TenantRole.Status.ACTIVE,
    ).values_list("role_id", flat=True)
    return set(direct) | set(inherited)


def effective_grants(membership):
    """Return active (permission_key, scope) pairs for an active membership/org (A6)."""
    role_ids = _active_role_ids(membership)
    if not role_ids:
        return set()
    pairs = RolePermissionGrant.objects.filter(
        role_id__in=role_ids,
        permission__is_active=True,
    ).values_list("permission__permission_key", "data_scope")
    return set(pairs)


def delegable_permission_keys(grantor_membership):
    """Keys a non-owner grantor may delegate: held keys ∩ DELEGABLE_KEYS (PW10)."""
    if not _is_active_context(grantor_membership):
        return frozenset()
    held = {key for key, _scope in effective_grants(grantor_membership)}
    return frozenset(held & DELEGABLE_KEYS)


def _bump_authorization_version(membership):
    type(membership).objects.filter(pk=membership.pk).update(
        authorization_version=F("authorization_version") + 1
    )


def _bump_group_members_version(group):
    member_ids = list(
        GroupMembership.objects.filter(
            organisation_id=group.organisation_id, group=group
        ).values_list("membership_id", flat=True)
    )
    if not member_ids:
        return
    # Avoid importing organisations.models directly (PW2).
    membership_model = GroupMembership._meta.get_field("membership").related_model
    membership_model.objects.filter(pk__in=member_ids).update(
        authorization_version=F("authorization_version") + 1
    )


def _role_permission_keys(role):
    return {
        key
        for key, _scope in RolePermissionGrant.objects.filter(
            role=role, permission__is_active=True
        ).values_list("permission__permission_key", "data_scope")
    }


def _assert_can_assign_role(*, granted_by, role, actor_is_owner):
    """Enforce PW10 delegation matrix."""
    if not _is_active_context(granted_by) or granted_by.organisation_id != role.organisation_id:
        raise DomainPermissionError("You cannot assign roles in this organisation.")
    if actor_is_owner:
        return
    held = {key for key, _scope in effective_grants(granted_by)}
    if "roles.assign" not in held:
        raise DomainPermissionError("You do not have permission to assign roles.")
    if not _role_permission_keys(role) <= delegable_permission_keys(granted_by):
        raise DomainPermissionError(
            "You cannot assign a role containing permissions you cannot delegate."
        )


@transaction.atomic
def assign_role(*, membership, role, granted_by, actor_is_owner=False):
    """Assign an active role directly to an active membership (A7, PW10)."""
    if role.organisation_id != membership.organisation_id:
        raise DomainValidationError("The role belongs to a different organisation.")
    if getattr(membership, "status", None) != "active":
        raise DomainValidationError("Roles can only be assigned to an active membership.")
    if role.status != TenantRole.Status.ACTIVE:
        raise DomainValidationError("An archived role cannot be assigned.")
    _assert_can_assign_role(granted_by=granted_by, role=role, actor_is_owner=actor_is_owner)

    try:
        assignment = MembershipRole.objects.create(
            organisation_id=membership.organisation_id,
            membership=membership,
            role=role,
            granted_by=granted_by,
        )
    except IntegrityError:
        raise DomainConflictError("That role is already assigned.") from None

    _bump_authorization_version(membership)
    record_authorization_event(
        event_type="role.assigned",
        organisation=membership.organisation,
        actor_membership=granted_by,
        target_type="membership",
        target_ref=str(membership.public_id),
        context={"role_key": role.role_key},
    )
    return assignment


@transaction.atomic
def revoke_role(*, membership, role, actor, actor_is_owner=False, now=None):
    """Revoke a direct role assignment, keeping history (A8, PW10)."""
    now = now or timezone.now()
    if role.organisation_id != membership.organisation_id:
        raise DomainValidationError("The role belongs to a different organisation.")
    if not _is_active_context(actor) or actor.organisation_id != role.organisation_id:
        raise DomainPermissionError("You cannot manage roles in this organisation.")
    if not actor_is_owner:
        held = {key for key, _scope in effective_grants(actor)}
        if "roles.assign" not in held:
            raise DomainPermissionError("You do not have permission to revoke roles.")

    updated = MembershipRole.objects.filter(
        organisation_id=membership.organisation_id,
        membership=membership,
        role=role,
        status=MembershipRole.Status.ACTIVE,
    ).update(status=MembershipRole.Status.REVOKED, updated_at=now)
    if not updated:
        raise DomainConflictError("That role is not assigned.")

    _bump_authorization_version(membership)
    record_authorization_event(
        event_type="role.revoked",
        organisation=membership.organisation,
        actor_membership=actor,
        target_type="membership",
        target_ref=str(membership.public_id),
        context={"role_key": role.role_key},
    )


@transaction.atomic
def add_member_to_group(*, group, membership, actor):
    """Add an active membership to an active group in the same organisation (A9)."""
    if group.organisation_id != membership.organisation_id:
        raise DomainValidationError("Group and membership belong to different organisations.")
    if group.status != TenantGroup.Status.ACTIVE:
        raise DomainValidationError("Cannot add members to an archived group.")
    if getattr(membership, "status", None) != "active":
        raise DomainValidationError("Only active memberships can be added to a group.")
    if not _is_active_context(actor) or actor.organisation_id != group.organisation_id:
        raise DomainPermissionError("You cannot manage groups in this organisation.")
    try:
        link = GroupMembership.objects.create(
            organisation_id=group.organisation_id, group=group, membership=membership
        )
    except IntegrityError:
        raise DomainConflictError("That member is already in the group.") from None
    _bump_authorization_version(membership)
    record_authorization_event(
        event_type="group.member_added",
        organisation=group.organisation,
        actor_membership=actor,
        target_type="group",
        target_ref=str(group.public_id),
        context={"membership": str(membership.public_id)},
    )
    return link


@transaction.atomic
def assign_group_role(*, group, role, granted_by, actor_is_owner=False):
    """Assign an active role to an active group, enforcing PW10 and bumping member versions."""
    if group.organisation_id != role.organisation_id:
        raise DomainValidationError("Group and role belong to different organisations.")
    if group.status != TenantGroup.Status.ACTIVE or role.status != TenantRole.Status.ACTIVE:
        raise DomainValidationError("Both group and role must be active.")
    _assert_can_assign_role(granted_by=granted_by, role=role, actor_is_owner=actor_is_owner)
    try:
        assignment = GroupRole.objects.create(
            organisation_id=group.organisation_id,
            group=group,
            role=role,
            granted_by=granted_by,
        )
    except IntegrityError:
        raise DomainConflictError("That role is already assigned to the group.") from None
    _bump_group_members_version(group)
    record_authorization_event(
        event_type="group.role_assigned",
        organisation=group.organisation,
        actor_membership=granted_by,
        target_type="group",
        target_ref=str(group.public_id),
        context={"role_key": role.role_key},
    )
    return assignment


# --- 3.07: resource scope resolution ----------------------------------------


def scopes_for(membership, permission_key):
    """Return the set of scopes the membership holds for one permission key (SC2)."""
    return {scope for key, scope in effective_grants(membership) if key == permission_key}


def apply_scope(*, membership, permission_key, queryset):
    """Restrict an already tenant-filtered queryset to the membership's scope (SC3)."""
    scopes = scopes_for(membership, permission_key)
    if not scopes:
        return queryset.none()
    if Scope.TENANT in scopes:
        return queryset

    model = queryset.model
    condition = Q(pk__in=[])
    if Scope.OWN in scopes:
        own_field = getattr(model, "SCOPE_OWN_FIELD", None)
        if own_field == "pk":
            condition |= Q(pk=membership.pk)
        elif own_field:
            condition |= Q(**{own_field: membership})
    if Scope.ASSIGNED in scopes:
        assigned_field = getattr(model, "SCOPE_ASSIGNED_FIELD", None)
        if assigned_field:
            condition |= Q(**{assigned_field: membership})
    # Scope.TEAM deferred until Phase 9 (SC5).
    return queryset.filter(condition)


# --- 3.11: the authorization engine -----------------------------------------


def get_effective_permissions(membership):
    return frozenset(key for key, _scope in effective_grants(membership))


def _object_in_scope(membership, obj, scopes):
    """True if obj belongs to the membership's org and satisfies a held scope.

    `obj` must be a tenant-owned child carrying `organisation_id`.
    """
    if getattr(obj, "organisation_id", None) != membership.organisation_id:
        return False
    if Scope.TENANT in scopes:
        return True
    model = type(obj)
    if Scope.OWN in scopes:
        own_field = getattr(model, "SCOPE_OWN_FIELD", None)
        if own_field == "pk" and getattr(obj, "pk", None) == membership.pk:
            return True
        if own_field and getattr(obj, f"{own_field}_id", None) == membership.id:
            return True
    if Scope.ASSIGNED in scopes:
        assigned_field = getattr(model, "SCOPE_ASSIGNED_FIELD", None)
        if assigned_field and _assigned_member_id(obj, assigned_field) == membership.id:
            return True
    return False


def _assigned_member_id(obj, path):
    """The member id at `path` (`field` or `link__field`), or None if any link is missing.

    Mirrors the lookup path `apply_scope` filters on, so a row listed for a member
    is also openable by them. A missing link never matches (fail closed).
    """
    *links, field = path.split("__")
    for link in links:
        obj = getattr(obj, link, None)
        if obj is None:
            return None
    return getattr(obj, f"{field}_id", None)


def has_tenant_permission(*, membership, permission_key, obj=None):
    """Single tenant authorization check (E1). Never consults platform/staff status."""
    if not _is_active_context(membership):
        return False
    scopes = scopes_for(membership, permission_key)
    if not scopes:
        return False
    if obj is None:
        return True
    return _object_in_scope(membership, obj, scopes)


def get_capability_document(membership):
    if not _is_active_context(membership):
        return {"organisation_id": None, "membership_id": None, "permissions": [], "version": None}
    return {
        "organisation_id": str(membership.organisation.public_id),
        "membership_id": str(membership.public_id),
        "permissions": sorted(get_effective_permissions(membership)),
        "version": membership.authorization_version,
    }
