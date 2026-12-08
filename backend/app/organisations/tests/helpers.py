"""Shared helpers for organisation tests (Task 3.11 onward).

Permission rows are created through the model registry (`apps.get_model`), not by
importing `permissions`. Domain apps may not import each other:
`core/tests/test_app_structure.py` scans every `.py` file under a domain app, tests
included.
"""

import uuid

from django.apps import apps


def grant_permission(organisation, membership, permission_key, scope="tenant"):
    """Give `membership` one role carrying `permission_key` at `scope`."""
    role_model = apps.get_model("permissions", "TenantRole")
    grant_model = apps.get_model("permissions", "RolePermissionGrant")
    permission_model = apps.get_model("permissions", "PermissionDefinition")
    assignment_model = apps.get_model("permissions", "MembershipRole")
    role_key = f"granted-{uuid.uuid4().hex[:12]}"
    role = role_model.objects.create(organisation=organisation, name=role_key, role_key=role_key)
    grant_model.objects.create(
        organisation=organisation,
        role=role,
        permission=permission_model.objects.get(permission_key=permission_key),
        data_scope=scope,
    )
    assignment_model.objects.create(organisation=organisation, membership=membership, role=role)
    return membership


def grant_members_invite(organisation, membership):
    """Give `membership` the members.invite permission at tenant scope (Task 3.11 gate)."""
    return grant_permission(organisation, membership, "members.invite")


PASSWORD = "Correct-Horse-9-battery"  # noqa: S105 - test fixture


def make_org(name="Acme Retail", slug="acme-retail", status="active"):
    organisation_model = apps.get_model("organisations", "Organisation")
    return organisation_model.objects.create(name=name, slug=slug, status=status)


def make_user(email):
    return apps.get_model("user", "User").objects.create_user(email=email, password=PASSWORD)


def make_member(organisation, email, status="active"):
    """An organisation membership for a new user, with the given status."""
    membership_model = apps.get_model("organisations", "OrganisationMembership")
    return membership_model.objects.create(
        organisation=organisation, user=make_user(email), status=status
    )
