"""Task 5.04 — role API (RED).

Written before the code exists (CLAUDE.md section 4, step 4). Expected to fail until
the code in docs/engineering/proposals/phase-05-consolidated-proposal.md is
incorporated.

Encoded decisions: P5-E1 (error shape), and the delegation rule from 3.06: a caller
can assign only delegable permission keys, and permissions.assign / roles.assign /
billing.* are never delegable.
"""

import uuid

import pytest
from django.apps import apps

from core.tests.api_test_helpers import (
    ROLES_URL,
    acting_as,
    grant_permission,
    make_member,
    make_org,
    make_owner,
    member_url,
    role_url,
    signed_in_client,
)


def _role_model():
    return apps.get_model("permissions", "TenantRole")


def _make_role(org, role_key="custom-support", name="Custom Support", is_system=False):
    return _role_model().objects.create(
        organisation=org, name=name, role_key=role_key, is_system=is_system
    )


# --- list ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_list_roles_requires_roles_view():
    org = make_org()
    plain = make_member(org, "plain@example.com")

    response = acting_as(signed_in_client(plain.user), org).get(ROLES_URL)

    assert response.status_code == 403


@pytest.mark.django_db
def test_list_roles_shows_only_the_active_tenants_roles():
    org = make_org(name="Own", slug="own-co")
    other = make_org(name="Other", slug="other-co")
    viewer = make_member(org, "viewer@example.com")
    grant_permission(org, viewer, "roles.view")
    _make_role(org, role_key="own-role", name="Own Role")
    _make_role(other, role_key="foreign-role", name="Foreign Role")

    response = acting_as(signed_in_client(viewer.user), org).get(ROLES_URL)

    assert response.status_code == 200
    names = {row["name"] for row in response.json()["results"]}
    assert "Own Role" in names
    assert "Foreign Role" not in names


# --- create -------------------------------------------------------------------------


@pytest.mark.django_db
def test_create_custom_role_returns_201_and_is_not_a_system_role():
    org = make_org()
    admin = make_owner(org, "owner@example.com")

    response = acting_as(signed_in_client(admin.user), org).post(
        ROLES_URL,
        {"name": "Shift Lead", "role_key": "shift-lead", "description": "Leads a shift."},
        format="json",
    )

    assert response.status_code == 201
    body = response.json()
    assert body["role_key"] == "shift-lead"
    assert body["is_system"] is False
    assert _role_model().objects.get(organisation=org, role_key="shift-lead").is_system is False


@pytest.mark.django_db
def test_create_role_ignores_a_forged_is_system_flag():
    org = make_org()
    admin = make_owner(org, "owner@example.com")

    acting_as(signed_in_client(admin.user), org).post(
        ROLES_URL,
        {"name": "Sneaky", "role_key": "sneaky", "is_system": True},
        format="json",
    )

    assert _role_model().objects.get(organisation=org, role_key="sneaky").is_system is False


@pytest.mark.django_db
def test_create_role_requires_roles_create():
    org = make_org()
    viewer = make_member(org, "viewer@example.com")
    grant_permission(org, viewer, "roles.view")

    response = acting_as(signed_in_client(viewer.user), org).post(
        ROLES_URL, {"name": "Nope", "role_key": "nope"}, format="json"
    )

    assert response.status_code == 403


@pytest.mark.django_db
def test_create_role_rejects_a_duplicate_key():
    org = make_org()
    admin = make_owner(org, "owner@example.com")
    _make_role(org, role_key="duplicate")

    response = acting_as(signed_in_client(admin.user), org).post(
        ROLES_URL, {"name": "Again", "role_key": "duplicate"}, format="json"
    )

    assert response.status_code == 409
    assert response.json()["code"] == "conflict"


@pytest.mark.django_db
@pytest.mark.parametrize("role_key", ["Has Spaces", "UPPER", "-leading", ""])
def test_create_role_rejects_an_invalid_role_key(role_key):
    org = make_org()
    admin = make_owner(org, "owner@example.com")

    response = acting_as(signed_in_client(admin.user), org).post(
        ROLES_URL, {"name": "Bad", "role_key": role_key}, format="json"
    )

    assert response.status_code == 400
    assert "role_key" in response.json()


# --- update -------------------------------------------------------------------------


@pytest.mark.django_db
def test_update_custom_role_changes_name_and_description():
    org = make_org()
    admin = make_owner(org, "owner@example.com")
    role = _make_role(org)

    response = acting_as(signed_in_client(admin.user), org).patch(
        role_url(role.public_id),
        {"name": "Renamed", "description": "Updated."},
        format="json",
    )

    assert response.status_code == 200
    role.refresh_from_db()
    assert role.name == "Renamed"
    assert role.description == "Updated."


@pytest.mark.django_db
def test_update_system_role_is_a_conflict():
    org = make_org()
    admin = make_owner(org, "owner@example.com")
    system_role = _make_role(org, role_key="manager", name="Manager", is_system=True)

    response = acting_as(signed_in_client(admin.user), org).patch(
        role_url(system_role.public_id), {"name": "Hacked"}, format="json"
    )

    assert response.status_code == 409
    system_role.refresh_from_db()
    assert system_role.name == "Manager"


@pytest.mark.django_db
def test_update_role_requires_roles_update():
    org = make_org()
    viewer = make_member(org, "viewer@example.com")
    grant_permission(org, viewer, "roles.view")
    role = _make_role(org)

    response = acting_as(signed_in_client(viewer.user), org).patch(
        role_url(role.public_id), {"name": "Nope"}, format="json"
    )

    assert response.status_code == 403


@pytest.mark.django_db
def test_update_role_of_another_tenant_is_404():
    org = make_org(name="Own", slug="own-co")
    other = make_org(name="Other", slug="other-co")
    admin = make_owner(org, "owner@example.com")
    foreign = _make_role(other, role_key="foreign")

    response = acting_as(signed_in_client(admin.user), org).patch(
        role_url(foreign.public_id), {"name": "Stolen"}, format="json"
    )

    assert response.status_code == 404
    assert response.json()["code"] == "not_found"
    foreign.refresh_from_db()
    assert foreign.name == "Custom Support"


# --- assign permissions -------------------------------------------------------------


@pytest.mark.django_db
def test_set_permissions_replaces_the_grant_set():
    org = make_org()
    admin = make_owner(org, "owner@example.com")
    grant_permission(org, admin, "permissions.assign")
    role = _make_role(org)
    grant_model = apps.get_model("permissions", "RolePermissionGrant")
    grant_model.objects.create(
        organisation=org,
        role=role,
        permission=apps.get_model("permissions", "PermissionDefinition").objects.get(
            permission_key="analytics.view"
        ),
        data_scope="tenant",
    )

    response = acting_as(signed_in_client(admin.user), org).put(
        role_url(role.public_id, "permissions/"),
        {"permission_keys": ["members.view", "conversations.view"]},
        format="json",
    )

    assert response.status_code == 200
    keys = set(
        grant_model.objects.filter(role=role).values_list("permission__permission_key", flat=True)
    )
    assert keys == {"members.view", "conversations.view"}


@pytest.mark.django_db
def test_set_permissions_refuses_a_non_delegable_key_with_403():
    org = make_org()
    admin = make_owner(org, "owner@example.com")
    role = _make_role(org)

    response = acting_as(signed_in_client(admin.user), org).put(
        role_url(role.public_id, "permissions/"),
        {"permission_keys": ["billing.manage"]},
        format="json",
    )

    assert response.status_code == 403
    assert (
        not apps.get_model("permissions", "RolePermissionGrant").objects.filter(role=role).exists()
    )


@pytest.mark.django_db
def test_set_permissions_rejects_an_unknown_key_with_400():
    org = make_org()
    admin = make_owner(org, "owner@example.com")
    role = _make_role(org)

    response = acting_as(signed_in_client(admin.user), org).put(
        role_url(role.public_id, "permissions/"),
        {"permission_keys": ["does.not.exist"]},
        format="json",
    )

    assert response.status_code == 400


@pytest.mark.django_db
def test_set_permissions_requires_permissions_assign():
    org = make_org()
    editor = make_member(org, "editor@example.com")
    grant_permission(org, editor, "roles.update")
    role = _make_role(org)

    response = acting_as(signed_in_client(editor.user), org).put(
        role_url(role.public_id, "permissions/"),
        {"permission_keys": ["members.view"]},
        format="json",
    )

    assert response.status_code == 403


# --- assign and revoke a role to a member ------------------------------------------


@pytest.mark.django_db
def test_assign_role_to_a_member_returns_201():
    org = make_org()
    admin = make_owner(org, "owner@example.com")
    grant_permission(org, admin, "roles.assign")
    target = make_member(org, "target@example.com")
    role = _make_role(org)

    response = acting_as(signed_in_client(admin.user), org).post(
        member_url(target.public_id, "roles/"), {"role_id": str(role.public_id)}, format="json"
    )

    assert response.status_code == 201
    assert response.json()["role_key"] == "custom-support"


@pytest.mark.django_db
def test_assign_role_requires_roles_assign():
    org = make_org()
    actor = make_member(org, "actor@example.com")
    grant_permission(org, actor, "roles.update")
    target = make_member(org, "target@example.com")
    role = _make_role(org)

    response = acting_as(signed_in_client(actor.user), org).post(
        member_url(target.public_id, "roles/"), {"role_id": str(role.public_id)}, format="json"
    )

    assert response.status_code == 403


@pytest.mark.django_db
def test_assign_role_of_another_tenant_is_404():
    org = make_org(name="Own", slug="own-co")
    other = make_org(name="Other", slug="other-co")
    admin = make_owner(org, "owner@example.com")
    grant_permission(org, admin, "roles.assign")
    target = make_member(org, "target@example.com")
    foreign = _make_role(other, role_key="foreign")

    response = acting_as(signed_in_client(admin.user), org).post(
        member_url(target.public_id, "roles/"), {"role_id": str(foreign.public_id)}, format="json"
    )

    assert response.status_code == 404
    assert response.json()["code"] == "not_found"


@pytest.mark.django_db
def test_assign_role_with_a_random_uuid_is_404():
    org = make_org()
    admin = make_owner(org, "owner@example.com")
    grant_permission(org, admin, "roles.assign")
    target = make_member(org, "target@example.com")

    response = acting_as(signed_in_client(admin.user), org).post(
        member_url(target.public_id, "roles/"),
        {"role_id": str(uuid.uuid4())},
        format="json",
    )

    assert response.status_code == 404
    assert response.json()["code"] == "not_found"


@pytest.mark.django_db
def test_revoke_role_removes_the_assignment_and_returns_204():
    org = make_org()
    admin = make_owner(org, "owner@example.com")
    grant_permission(org, admin, "roles.assign")
    target = make_member(org, "target@example.com")
    role = _make_role(org)
    client = acting_as(signed_in_client(admin.user), org)
    client.post(
        member_url(target.public_id, "roles/"), {"role_id": str(role.public_id)}, format="json"
    )

    response = client.post(member_url(target.public_id, f"roles/{role.public_id}/revoke/"))

    assert response.status_code == 204
    assert (
        not apps.get_model("permissions", "MembershipRole")
        .objects.filter(membership=target, role=role, status="active")
        .exists()
    )
