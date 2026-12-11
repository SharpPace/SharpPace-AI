"""The platform permission catalogue (Task 3.04).

Single source of truth for every permission key the application understands (48 keys).
"""

_NON_DELEGABLE = frozenset(
    {
        "permissions.assign",
        "roles.assign",
        "billing.view",
        "billing.manage",
    }
)

_HIGH_RISK = frozenset(
    {
        "members.remove",
        "roles.assign",
        "permissions.assign",
        "integrations.connect",
        "integrations.disconnect",
        "billing.manage",
    }
)

_MEDIUM_RISK = frozenset(
    {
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
)

_KEYS = [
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
    ("knowledge.create", "Create a knowledge base."),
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
    ("support.view", "View support tickets."),
    ("support.create", "Create a support ticket."),
    ("support.update", "Update a support ticket."),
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


def _risk(key):
    if key in _HIGH_RISK:
        return "high"
    if key in _MEDIUM_RISK:
        return "medium"
    return "low"


def _entry(key, description):
    resource, action = key.split(".", 1)
    risk = _risk(key)
    return {
        "permission_key": key,
        "resource": resource,
        "action": action,
        "description": description,
        "risk_level": risk,
        "is_sensitive": risk != "low",
        "is_delegable": key not in _NON_DELEGABLE,
        "is_active": True,
    }


PERMISSION_CATALOGUE = [_entry(key, description) for key, description in _KEYS]

PERMISSION_KEYS = frozenset(entry["permission_key"] for entry in PERMISSION_CATALOGUE)

DELEGABLE_KEYS = frozenset(
    entry["permission_key"] for entry in PERMISSION_CATALOGUE if entry["is_delegable"]
)
