"""Seed the initial 44-key permission catalogue (Task 3.04).

Snapshots the initial key list directly inside the migration so later phases
adding new keys do so in their own migrations without causing drift.
"""

from django.db import migrations

_NON_DELEGABLE = {"permissions.assign", "roles.assign", "billing.view", "billing.manage"}
_HIGH_RISK = {
    "members.remove",
    "roles.assign",
    "permissions.assign",
    "integrations.connect",
    "integrations.disconnect",
    "billing.manage",
}
_MEDIUM_RISK = {
    "members.invite",
    "members.suspend",
    "groups.archive",
    "roles.archive",
    "agents.publish",
    "knowledge.archive",
    "conversations.export",
    "integrations.update",
    "analytics.export",
    "billing.view",
    "audit.view",
}
_INITIAL_KEYS = [
    ("dashboard.view", "View the organisation dashboard."),
    ("members.view", "View organisation members."),
    ("members.invite", "Invite new members."),
    ("members.update", "Update a member's profile within the organisation."),
    ("members.suspend", "Suspend a member."),
    ("members.remove", "Remove (revoke) a member."),
    ("groups.view", "View authorization groups."),
    ("groups.create", "Create an authorization group."),
    ("groups.update", "Update an authorization group."),
    ("groups.archive", "Archive an authorization group."),
    ("roles.view", "View roles."),
    ("roles.create", "Create a role."),
    ("roles.update", "Update a role."),
    ("roles.archive", "Archive a role."),
    ("roles.assign", "Assign a role to a member or group."),
    ("permissions.view", "View the permission catalogue and grants."),
    ("permissions.assign", "Grant or revoke a permission on a role."),
    ("agents.view", "View agents."),
    ("agents.create", "Create an agent."),
    ("agents.configure", "Configure an agent."),
    ("agents.publish", "Publish or activate an agent version."),
    ("agents.pause", "Pause an agent."),
    ("knowledge.view", "View knowledge sources and documents."),
    ("knowledge.source_create", "Register a knowledge source."),
    ("knowledge.ingest", "Trigger knowledge ingestion."),
    ("knowledge.update", "Update a knowledge source."),
    ("knowledge.archive", "Archive a knowledge source."),
    ("conversations.view", "View conversations."),
    ("conversations.reply", "Reply in a conversation."),
    ("conversations.assign", "Assign a conversation."),
    ("conversations.close", "Close a conversation."),
    ("conversations.export", "Export conversations."),
    ("escalations.view", "View escalations."),
    ("escalations.assign", "Assign an escalation."),
    ("escalations.resolve", "Resolve an escalation."),
    ("integrations.view", "View integrations."),
    ("integrations.connect", "Connect an integration."),
    ("integrations.update", "Update an integration."),
    ("integrations.disconnect", "Disconnect an integration."),
    ("analytics.view", "View analytics."),
    ("analytics.export", "Export analytics."),
    ("audit.view", "View the authorization audit trail."),
    ("billing.view", "View billing information."),
    ("billing.manage", "Manage billing and subscription."),
]


def _build_entries():
    entries = []
    for key, description in _INITIAL_KEYS:
        resource, action = key.split(".", 1)
        risk = "high" if key in _HIGH_RISK else ("medium" if key in _MEDIUM_RISK else "low")
        entries.append(
            {
                "permission_key": key,
                "resource": resource,
                "action": action,
                "description": description,
                "risk_level": risk,
                "is_sensitive": risk != "low",
                "is_delegable": key not in _NON_DELEGABLE,
                "is_active": True,
            }
        )
    return entries


def seed(apps, schema_editor):
    PermissionDefinition = apps.get_model("permissions", "PermissionDefinition")
    db_alias = schema_editor.connection.alias
    existing = set(
        PermissionDefinition.objects.using(db_alias).values_list("permission_key", flat=True)
    )
    to_create = [
        PermissionDefinition(**entry)
        for entry in _build_entries()
        if entry["permission_key"] not in existing
    ]
    PermissionDefinition.objects.using(db_alias).bulk_create(to_create)


def unseed(apps, schema_editor):
    PermissionDefinition = apps.get_model("permissions", "PermissionDefinition")
    db_alias = schema_editor.connection.alias
    keys = [key for key, _ in _INITIAL_KEYS]
    PermissionDefinition.objects.using(db_alias).filter(permission_key__in=keys).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("permissions", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(seed, unseed),
    ]
