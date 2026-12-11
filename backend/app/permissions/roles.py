"""System role templates (Task 3.05, rbac-design section 8)."""

from permissions.catalogue import PERMISSION_KEYS
from permissions.scopes import Scope

_SUPPORT_GRANTS = {
    "dashboard.view": Scope.TENANT,
    "conversations.view": Scope.ASSIGNED,
    "conversations.reply": Scope.ASSIGNED,
    "conversations.close": Scope.ASSIGNED,
    "escalations.view": Scope.ASSIGNED,
    "escalations.resolve": Scope.ASSIGNED,
    "support.view": Scope.ASSIGNED,
    "support.create": Scope.ASSIGNED,
    "support.update": Scope.ASSIGNED,
    "knowledge.view": Scope.TENANT,
}

_MANAGER_GRANTS = {
    "dashboard.view": Scope.TENANT,
    "members.view": Scope.TENANT,
    "conversations.view": Scope.TENANT,
    "conversations.reply": Scope.TENANT,
    "conversations.assign": Scope.TENANT,
    "conversations.close": Scope.TENANT,
    "escalations.view": Scope.TENANT,
    "escalations.assign": Scope.TENANT,
    "escalations.resolve": Scope.TENANT,
    "support.view": Scope.TENANT,
    "support.create": Scope.TENANT,
    "support.update": Scope.TENANT,
    "knowledge.view": Scope.TENANT,
    "analytics.view": Scope.TENANT,
}

_ANALYST_GRANTS = {
    "dashboard.view": Scope.TENANT,
    "analytics.view": Scope.TENANT,
    "conversations.view": Scope.TENANT,
}

_ADMIN_GRANTS = {key: Scope.TENANT for key in PERMISSION_KEYS if not key.startswith("billing.")}

_OWNER_GRANTS = {key: Scope.TENANT for key in PERMISSION_KEYS}

SYSTEM_ROLE_TEMPLATES = {
    "owner": {
        "name": "Owner",
        "description": "Full tenant administration and billing.",
        "grants": _OWNER_GRANTS,
    },
    "administrator": {
        "name": "Administrator",
        "description": "Delegated tenant administration, excluding billing and ownership.",
        "grants": _ADMIN_GRANTS,
    },
    "manager": {
        "name": "Manager",
        "description": "Team-level operations and reporting.",
        "grants": _MANAGER_GRANTS,
    },
    "support_agent": {
        "name": "Support Agent",
        "description": "Handle assigned conversations and escalations.",
        "grants": _SUPPORT_GRANTS,
    },
    "analyst": {
        "name": "Analyst",
        "description": "Read-only analytics and reporting.",
        "grants": _ANALYST_GRANTS,
    },
}

SYSTEM_ROLE_KEYS = frozenset(SYSTEM_ROLE_TEMPLATES)
