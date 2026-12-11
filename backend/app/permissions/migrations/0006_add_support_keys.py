"""Add the support.view, support.create and support.update permission keys (Task 5.08).

Owner decision 2026-12-11: the staff conversation and escalation APIs use existing
catalogue keys, and only these three are new. The grants follow the system role
templates (permissions/roles.py): Support Agent at assigned scope; Manager,
Administrator and Owner at tenant scope; Analyst none. Idempotent: keys use
get_or_create and grants use ignore_conflicts against the unique
(organisation, role, permission, data_scope) constraint. Reversible: the reverse
removes the grants, then the keys.
"""

from django.db import migrations

_KEYS = {
    "support.view": "View support tickets.",
    "support.create": "Create a support ticket.",
    "support.update": "Update a support ticket.",
}
_GRANT_SCOPES = {
    "support_agent": "assigned",
    "manager": "tenant",
    "administrator": "tenant",
    "owner": "tenant",
}


def seed_keys(apps, schema_editor):
    PermissionDefinition = apps.get_model("permissions", "PermissionDefinition")
    db_alias = schema_editor.connection.alias
    for key, description in _KEYS.items():
        resource, action = key.split(".", 1)
        PermissionDefinition.objects.using(db_alias).get_or_create(
            permission_key=key,
            defaults={
                "resource": resource,
                "action": action,
                "description": description,
                "risk_level": "low",
                "is_sensitive": False,
                "is_delegable": True,
                "is_active": True,
            },
        )


def unseed_keys(apps, schema_editor):
    PermissionDefinition = apps.get_model("permissions", "PermissionDefinition")
    db_alias = schema_editor.connection.alias
    PermissionDefinition.objects.using(db_alias).filter(permission_key__in=_KEYS).delete()


def grant_to_system_roles(apps, schema_editor):
    PermissionDefinition = apps.get_model("permissions", "PermissionDefinition")
    TenantRole = apps.get_model("permissions", "TenantRole")
    RolePermissionGrant = apps.get_model("permissions", "RolePermissionGrant")
    db_alias = schema_editor.connection.alias
    permissions = list(
        PermissionDefinition.objects.using(db_alias).filter(permission_key__in=_KEYS)
    )
    roles = TenantRole.objects.using(db_alias).filter(is_system=True, role_key__in=_GRANT_SCOPES)
    RolePermissionGrant.objects.using(db_alias).bulk_create(
        [
            RolePermissionGrant(
                organisation_id=role.organisation_id,
                role=role,
                permission=permission,
                data_scope=_GRANT_SCOPES[role.role_key],
            )
            for role in roles
            for permission in permissions
        ],
        ignore_conflicts=True,
    )


def revoke_from_system_roles(apps, schema_editor):
    RolePermissionGrant = apps.get_model("permissions", "RolePermissionGrant")
    db_alias = schema_editor.connection.alias
    RolePermissionGrant.objects.using(db_alias).filter(
        permission__permission_key__in=_KEYS
    ).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("permissions", "0005_add_knowledge_create"),
    ]

    operations = [
        migrations.RunPython(seed_keys, unseed_keys),
        migrations.RunPython(grant_to_system_roles, revoke_from_system_roles),
    ]
