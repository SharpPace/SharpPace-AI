"""Add the knowledge.create permission key (P7-OD3, Task 5.06).

Seeds one key into the permission catalogue and grants it to the existing
system owner and administrator roles in every organisation. Idempotent: the
grant uses ignore_conflicts against the unique (organisation, role,
permission, data_scope) constraint.
"""

from django.db import migrations

_KEY = "knowledge.create"
_DESCRIPTION = "Create a knowledge base."
_GRANTED_SYSTEM_ROLES = ("owner", "administrator")


def seed_key(apps, schema_editor):
    PermissionDefinition = apps.get_model("permissions", "PermissionDefinition")
    db_alias = schema_editor.connection.alias
    PermissionDefinition.objects.using(db_alias).get_or_create(
        permission_key=_KEY,
        defaults={
            "resource": "knowledge",
            "action": "create",
            "description": _DESCRIPTION,
            "risk_level": "low",
            "is_sensitive": False,
            "is_delegable": True,
            "is_active": True,
        },
    )


def unseed_key(apps, schema_editor):
    PermissionDefinition = apps.get_model("permissions", "PermissionDefinition")
    db_alias = schema_editor.connection.alias
    PermissionDefinition.objects.using(db_alias).filter(permission_key=_KEY).delete()


def grant_to_system_roles(apps, schema_editor):
    PermissionDefinition = apps.get_model("permissions", "PermissionDefinition")
    TenantRole = apps.get_model("permissions", "TenantRole")
    RolePermissionGrant = apps.get_model("permissions", "RolePermissionGrant")
    db_alias = schema_editor.connection.alias
    permission = PermissionDefinition.objects.using(db_alias).get(permission_key=_KEY)
    roles = TenantRole.objects.using(db_alias).filter(
        is_system=True, role_key__in=_GRANTED_SYSTEM_ROLES
    )
    RolePermissionGrant.objects.using(db_alias).bulk_create(
        [
            RolePermissionGrant(
                organisation_id=role.organisation_id,
                role=role,
                permission=permission,
                data_scope="tenant",
            )
            for role in roles
        ],
        ignore_conflicts=True,
    )


def revoke_from_system_roles(apps, schema_editor):
    RolePermissionGrant = apps.get_model("permissions", "RolePermissionGrant")
    db_alias = schema_editor.connection.alias
    RolePermissionGrant.objects.using(db_alias).filter(permission__permission_key=_KEY).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("permissions", "0004_assignments_groups"),
    ]

    operations = [
        migrations.RunPython(seed_key, unseed_key),
        migrations.RunPython(grant_to_system_roles, revoke_from_system_roles),
    ]
