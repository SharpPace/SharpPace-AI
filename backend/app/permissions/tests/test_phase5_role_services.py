"""Coverage tests for permissions/role_services.py (Task 5.04).

Covers the database-race branch of create_custom_role, partial updates, the system-role
guard on grant replacement, the grantor-does-not-hold refusal, and the invalidation of
assignees' cached authorization on grant replacement.
"""

from unittest import mock

import pytest
from django.apps import apps
from django.db import IntegrityError

from core.exceptions import DomainConflictError, DomainPermissionError
from core.tests.api_test_helpers import grant_permission, make_member, make_org, make_owner
from permissions.role_services import (
    create_custom_role,
    replace_role_permissions,
    update_custom_role,
)


def _role(org, role_key="custom-role", is_system=False):
    return apps.get_model("permissions", "TenantRole").objects.create(
        organisation=org, name="Custom", role_key=role_key, is_system=is_system
    )


def _grant_keys(role):
    return set(
        apps.get_model("permissions", "RolePermissionGrant")
        .objects.filter(role=role)
        .values_list("permission__permission_key", flat=True)
    )


@pytest.mark.django_db
def test_create_custom_role_maps_a_database_race_on_the_key_to_a_conflict():
    org = make_org()
    owner = make_owner(org, "owner@example.com")

    with mock.patch.object(
        apps.get_model("permissions", "TenantRole").objects, "create", side_effect=IntegrityError
    ):
        with pytest.raises(DomainConflictError):
            create_custom_role(
                organisation=org,
                name="Race",
                role_key="race-role",
                actor_membership=owner,
            )


@pytest.mark.django_db
def test_update_custom_role_changes_only_the_name_when_only_name_is_given():
    org = make_org()
    owner = make_owner(org, "owner@example.com")
    role = _role(org)

    update_custom_role(role=role, actor_membership=owner, name="Renamed")

    role.refresh_from_db()
    assert role.name == "Renamed"
    assert role.description == ""


@pytest.mark.django_db
def test_update_custom_role_changes_only_the_description_when_only_description_is_given():
    org = make_org()
    owner = make_owner(org, "owner@example.com")
    role = _role(org)

    update_custom_role(role=role, actor_membership=owner, description="Leads a shift.")

    role.refresh_from_db()
    assert role.description == "Leads a shift."
    assert role.name == "Custom"


@pytest.mark.django_db
def test_replace_role_permissions_refuses_a_system_role():
    org = make_org()
    owner = make_owner(org, "owner@example.com")
    system_role = _role(org, role_key="manager", is_system=True)

    with pytest.raises(DomainConflictError):
        replace_role_permissions(
            role=system_role,
            permission_keys=["members.view"],
            actor_membership=owner,
        )

    assert _grant_keys(system_role) == set()


@pytest.mark.django_db
def test_replace_role_permissions_refuses_a_key_the_grantor_does_not_hold():
    org = make_org()
    grantor = make_member(org, "grantor@example.com")
    grant_permission(org, grantor, "members.view")
    role = _role(org)

    with pytest.raises(DomainPermissionError):
        replace_role_permissions(
            role=role,
            permission_keys=["analytics.view"],
            actor_membership=grantor,
        )

    assert _grant_keys(role) == set()


@pytest.mark.django_db
def test_replace_role_permissions_with_an_empty_list_clears_the_grants():
    org = make_org()
    owner = make_owner(org, "owner@example.com")
    role = _role(org)
    replace_role_permissions(
        role=role, permission_keys=["members.view"], actor_membership=owner
    )

    replace_role_permissions(role=role, permission_keys=[], actor_membership=owner)

    assert _grant_keys(role) == set()


@pytest.mark.django_db
def test_replace_role_permissions_invalidates_the_cached_authorization_of_assignees():
    org = make_org()
    owner = make_owner(org, "owner@example.com")
    assignee = make_member(org, "assignee@example.com")
    role = _role(org)
    apps.get_model("permissions", "MembershipRole").objects.create(
        organisation=org, membership=assignee, role=role
    )
    before = assignee.authorization_version

    replace_role_permissions(
        role=role, permission_keys=["members.view"], actor_membership=owner
    )

    assignee.refresh_from_db()
    assert assignee.authorization_version == before + 1
