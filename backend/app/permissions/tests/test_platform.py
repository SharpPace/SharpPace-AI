"""Task 3.08 — platform administration tests (PA1–PA3).

Written before the implementation (CLAUDE.md section 4, step 4). Until
`permissions/platform.py` exists, the import below fails with ModuleNotFoundError.
That is the expected red state.

Decisions these tests encode (proposal in Markdown, awaiting project-owner
approval; the owner may change any of them, and the tests change with them):

- PA1: platform administration uses Django's own flags (`is_staff`, `is_superuser`).
  It is separate from tenant permissions. The tenant engine never consults it.
- PA2: three capabilities: `platform.view`, `platform.manage_tenants`,
  `platform.emergency_access`.
- PA3: a superuser holds all three. Staff hold `platform.view` only. Ordinary users
  and anonymous visitors hold none. Emergency access is superuser-only. An unknown
  capability is always refused.
"""

import ast
from pathlib import Path

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser

import permissions.platform as platform
from permissions.platform import (
    PLATFORM_CAPABILITIES,
    PLATFORM_EMERGENCY_ACCESS,
    PLATFORM_MANAGE_TENANTS,
    PLATFORM_VIEW,
    has_platform_capability,
    is_platform_admin,
)


def _user(email, *, staff=False, superuser=False):
    user = get_user_model().objects.create_user(email=email, password="Correct-Horse-9-battery")  # noqa: S106 - test fixture
    user.is_staff = staff
    user.is_superuser = superuser
    user.save()
    return user


@pytest.mark.unit
def test_capability_constants_match_the_three_decided_keys():
    assert PLATFORM_VIEW == "platform.view"
    assert PLATFORM_MANAGE_TENANTS == "platform.manage_tenants"
    assert PLATFORM_EMERGENCY_ACCESS == "platform.emergency_access"
    assert PLATFORM_CAPABILITIES == {
        PLATFORM_VIEW,
        PLATFORM_MANAGE_TENANTS,
        PLATFORM_EMERGENCY_ACCESS,
    }


@pytest.mark.django_db
def test_superuser_holds_every_capability():
    superuser = _user("root@example.com", staff=True, superuser=True)
    assert is_platform_admin(superuser) is True
    for capability in PLATFORM_CAPABILITIES:
        assert has_platform_capability(superuser, capability) is True, capability


@pytest.mark.django_db
def test_staff_user_holds_platform_view_only():
    staff = _user("staff@example.com", staff=True)
    assert is_platform_admin(staff) is True
    assert has_platform_capability(staff, PLATFORM_VIEW) is True
    assert has_platform_capability(staff, PLATFORM_MANAGE_TENANTS) is False


@pytest.mark.django_db
def test_staff_user_cannot_use_emergency_access():
    staff = _user("staff2@example.com", staff=True)
    assert has_platform_capability(staff, PLATFORM_EMERGENCY_ACCESS) is False


@pytest.mark.django_db
def test_ordinary_user_holds_no_platform_capability():
    ordinary = _user("member@example.com")
    assert is_platform_admin(ordinary) is False
    for capability in PLATFORM_CAPABILITIES:
        assert has_platform_capability(ordinary, capability) is False, capability


@pytest.mark.unit
def test_anonymous_visitor_holds_no_platform_capability():
    anonymous = AnonymousUser()
    assert is_platform_admin(anonymous) is False
    for capability in PLATFORM_CAPABILITIES:
        assert has_platform_capability(anonymous, capability) is False, capability


@pytest.mark.django_db
def test_unknown_capability_is_always_refused():
    superuser = _user("root2@example.com", staff=True, superuser=True)
    assert has_platform_capability(superuser, "platform.delete_everything") is False
    assert has_platform_capability(superuser, "") is False


@pytest.mark.unit
def test_platform_module_never_imports_the_tenant_engine():
    # PA1: the tenant engine never consults platform status, and platform code never
    # reaches into tenant authorization. Checked on the source, not on behaviour.
    tree = ast.parse(Path(platform.__file__).read_text(encoding="utf-8"))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module)
        elif isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
    forbidden = {
        "permissions.services",
        "permissions.models",
        "core.authorization",
        "organisations",
    }
    assert not any(
        module == name or module.startswith(f"{name}.") for module in imported for name in forbidden
    )
