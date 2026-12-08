"""Task 3.11 — DRF permission classes and the authorization facade (E3, E4).

Written before the implementation (CLAUDE.md section 4, step 4). Until
`core/authorization.py` and `core/permissions.py` exist, the imports below fail with
ModuleNotFoundError. That is the expected red state.

Decisions these tests encode (proposal in Markdown, awaiting project-owner
approval; the owner may change any of them, and the tests change with them):

- E3: `core/authorization.py` is the single facade. Every domain import is lazy, so
  the module has no top-level domain import. `core/permissions.py` likewise has no
  top-level domain import. `require_permission(key)` validates the key against the
  catalogue when the class is defined, so a typo fails at import time.
- E4: `IsActiveMember` requires `request.membership`. `HasTenantPermission` checks the
  view's `permission_key` (or the class key) through the engine. Object checks go
  through the same engine. `HasPlatformCapability` checks platform capability,
  separately from tenant permission.
- Fail closed: a view with no key at all is refused, even for an active member.
"""

import ast
from pathlib import Path
from types import SimpleNamespace

import pytest
from django.apps import apps
from django.contrib.auth import get_user_model
from django.test import RequestFactory

import core.authorization as authorization
import core.permissions as core_permissions
from core.permissions import (
    HasPlatformCapability,
    HasTenantPermission,
    IsActiveMember,
    require_permission,
)
from permissions.models import MembershipRole
from permissions.scopes import Scope
from permissions.tests.helpers import filler_role, grant_scope

PASSWORD = "Correct-Horse-9-battery"  # noqa: S105 - test fixture


def _org(name="Acme Retail", slug="acme-retail"):
    return apps.get_model("organisations", "Organisation").objects.create(name=name, slug=slug)


def _member(org, email="member@example.com", status="active"):
    user = get_user_model().objects.create_user(email=email, password=PASSWORD)
    membership_model = apps.get_model("organisations", "OrganisationMembership")
    return membership_model.objects.create(organisation=org, user=user, status=status)


def _user(email, *, staff=False, superuser=False):
    user = get_user_model().objects.create_user(email=email, password=PASSWORD)
    user.is_staff = staff
    user.is_superuser = superuser
    user.save()
    return user


def _request(membership=None, user=None):
    request = RequestFactory().get("/")
    request.membership = membership
    if user is not None:
        request.user = user
    return request


def _top_level_domain_imports(module):
    tree = ast.parse(Path(module.__file__).read_text(encoding="utf-8"))
    roots = set()
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and node.module:
            roots.add(node.module.split(".")[0])
        elif isinstance(node, ast.Import):
            roots.update(alias.name.split(".")[0] for alias in node.names)
    return roots


# --- E3: facade and class-level structure -------------------------------------


@pytest.mark.unit
def test_authorization_facade_has_no_top_level_domain_import():
    assert _top_level_domain_imports(authorization).isdisjoint(
        {"permissions", "organisations", "audit"}
    )


@pytest.mark.unit
def test_permission_classes_have_no_top_level_domain_import():
    assert _top_level_domain_imports(core_permissions).isdisjoint(
        {"permissions", "organisations", "audit"}
    )


@pytest.mark.unit
def test_facade_validates_permission_keys_against_the_catalogue():
    authorization.validate_permission_key("members.view")
    with pytest.raises(ValueError):
        authorization.validate_permission_key("members.nope")


@pytest.mark.unit
@pytest.mark.parametrize("bad_key", ["analytics", "", "analytics.viewer", "Analytics.View"])
def test_require_permission_rejects_unknown_keys_when_defined(bad_key):
    with pytest.raises(ValueError):
        require_permission(bad_key)


@pytest.mark.unit
def test_require_permission_builds_a_class_bound_to_the_key():
    permission_class = require_permission("analytics.view")
    assert issubclass(permission_class, HasTenantPermission)
    assert permission_class.permission_key == "analytics.view"


# --- E4: IsActiveMember --------------------------------------------------------


@pytest.mark.django_db
def test_is_active_member_allows_a_resolved_membership():
    member = _member(_org())
    assert IsActiveMember().has_permission(_request(membership=member), SimpleNamespace()) is True


@pytest.mark.django_db
def test_is_active_member_refuses_without_a_membership():
    assert IsActiveMember().has_permission(_request(membership=None), SimpleNamespace()) is False


@pytest.mark.unit
def test_is_active_member_has_a_message():
    assert IsActiveMember.message


# --- E4: HasTenantPermission ----------------------------------------------------


@pytest.mark.django_db
def test_tenant_permission_allows_a_holder_of_the_class_key():
    org = _org()
    member = _member(org)
    grant_scope(org, member, "analytics.view", Scope.TENANT)
    permission = require_permission("analytics.view")()
    assert permission.has_permission(_request(membership=member), SimpleNamespace()) is True


@pytest.mark.django_db
def test_tenant_permission_refuses_a_non_holder():
    org = _org()
    member = _member(org)
    grant_scope(org, member, "analytics.view", Scope.TENANT)
    permission = require_permission("members.view")()
    assert permission.has_permission(_request(membership=member), SimpleNamespace()) is False


@pytest.mark.django_db
def test_tenant_permission_refuses_without_a_membership():
    permission = require_permission("analytics.view")()
    assert permission.has_permission(_request(membership=None), SimpleNamespace()) is False


@pytest.mark.django_db
def test_view_key_overrides_the_class_key():
    org = _org()
    member = _member(org)
    grant_scope(org, member, "analytics.view", Scope.TENANT)
    permission = require_permission("members.view")()
    view = SimpleNamespace(permission_key="analytics.view")
    assert permission.has_permission(_request(membership=member), view) is True


@pytest.mark.django_db
def test_view_without_any_key_is_refused_even_for_an_active_member():
    org = _org()
    member = _member(org)
    grant_scope(org, member, "analytics.view", Scope.TENANT)
    assert (
        HasTenantPermission().has_permission(_request(membership=member), SimpleNamespace())
        is False
    )


@pytest.mark.django_db
def test_object_permission_allows_a_same_organisation_object_in_scope():
    org = _org()
    member = _member(org)
    grant_scope(org, member, "conversations.view", Scope.TENANT)
    obj = MembershipRole.objects.create(organisation=org, membership=member, role=filler_role(org))
    permission = require_permission("conversations.view")()
    assert (
        permission.has_object_permission(_request(membership=member), SimpleNamespace(), obj)
        is True
    )


@pytest.mark.django_db
def test_object_permission_refuses_a_foreign_organisation_object():
    acme = _org("Acme Retail", "acme-retail")
    globex = _org("Globex", "globex")
    member = _member(acme)
    grant_scope(acme, member, "conversations.view", Scope.TENANT)
    foreign = MembershipRole.objects.create(
        organisation=globex,
        membership=_member(globex, "other@example.com"),
        role=filler_role(globex),
    )
    permission = require_permission("conversations.view")()
    assert (
        permission.has_object_permission(_request(membership=member), SimpleNamespace(), foreign)
        is False
    )


@pytest.mark.django_db
def test_object_permission_refuses_without_a_membership():
    org = _org()
    obj = MembershipRole.objects.create(
        organisation=org, membership=_member(org, "x@example.com"), role=filler_role(org)
    )
    permission = require_permission("conversations.view")()
    assert (
        permission.has_object_permission(_request(membership=None), SimpleNamespace(), obj) is False
    )


# --- E4: HasPlatformCapability ---------------------------------------------------


@pytest.mark.django_db
def test_platform_capability_allows_a_superuser():
    superuser = _user("root@example.com", staff=True, superuser=True)
    permission = type("ViewPlatform", (HasPlatformCapability,), {"capability": "platform.view"})()
    assert permission.has_permission(_request(user=superuser), SimpleNamespace()) is True


@pytest.mark.django_db
def test_platform_capability_refuses_an_ordinary_user():
    ordinary = _user("member@example.com")
    permission = type("ViewPlatform", (HasPlatformCapability,), {"capability": "platform.view"})()
    assert permission.has_permission(_request(user=ordinary), SimpleNamespace()) is False


@pytest.mark.django_db
def test_platform_capability_refuses_a_request_without_a_user():
    permission = type("ViewPlatform", (HasPlatformCapability,), {"capability": "platform.view"})()
    assert permission.has_permission(_request(), SimpleNamespace()) is False


@pytest.mark.django_db
def test_view_platform_capability_overrides_the_class_capability():
    staff = _user("staff@example.com", staff=True)
    superuser = _user("root@example.com", staff=True, superuser=True)
    permission = type("ViewPlatform", (HasPlatformCapability,), {"capability": "platform.view"})()
    view = SimpleNamespace(platform_capability="platform.emergency_access")
    assert permission.has_permission(_request(user=staff), view) is False
    assert permission.has_permission(_request(user=superuser), view) is True


# --- E3: facade delegation -------------------------------------------------------


@pytest.mark.django_db
def test_facade_has_tenant_permission_delegates_to_the_engine():
    org = _org()
    member = _member(org)
    grant_scope(org, member, "analytics.view", Scope.TENANT)
    assert (
        authorization.has_tenant_permission(membership=member, permission_key="analytics.view")
        is True
    )
    assert (
        authorization.has_tenant_permission(membership=member, permission_key="members.view")
        is False
    )


@pytest.mark.django_db
def test_facade_filter_queryset_by_scope_delegates_to_apply_scope():
    org = _org()
    member = _member(org)
    grant_scope(org, member, "conversations.view", Scope.TENANT)
    queryset = MembershipRole.objects.filter(organisation=org)
    result = authorization.filter_queryset_by_scope(
        membership=member, permission_key="conversations.view", queryset=queryset
    )
    assert set(result) == set(queryset)


@pytest.mark.django_db
def test_facade_platform_capability_delegates_to_platform():
    superuser = _user("root@example.com", staff=True, superuser=True)
    ordinary = _user("member@example.com")
    assert authorization.has_platform_capability(superuser, "platform.view") is True
    assert authorization.has_platform_capability(ordinary, "platform.view") is False


@pytest.mark.django_db
def test_facade_get_effective_permissions_delegates_to_the_engine():
    org = _org()
    member = _member(org)
    grant_scope(org, member, "analytics.view", Scope.TENANT)
    assert authorization.get_effective_permissions(member) == frozenset({"analytics.view"})


@pytest.mark.django_db
def test_facade_get_capability_document_delegates_to_the_engine():
    org = _org()
    member = _member(org)
    grant_scope(org, member, "analytics.view", Scope.TENANT)
    document = authorization.get_capability_document(member)
    assert document["organisation_id"] == str(org.public_id)
    assert document["permissions"] == ["analytics.view"]
