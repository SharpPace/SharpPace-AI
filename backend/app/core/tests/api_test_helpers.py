"""Shared helpers for Phase 5 API tests (Tasks 5.01 to 5.12).

Lives in `core/tests` because `core` is not a domain app. Domain apps may import
this module. It imports no domain app module: rows are created through
`apps.get_model` and routes are reached through `reverse()` or the URL constants
below (CLAUDE.md section 5a: one helper, not one copy per app).
"""

import uuid

from django.apps import apps
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

PASSWORD = "Correct-Horse-9-battery"  # noqa: S105 - test fixture

ORGANISATIONS_URL = "/api/v1/organisations/"
CURRENT_ORGANISATION_URL = "/api/v1/organisations/current/"
MEMBERS_URL = "/api/v1/organisations/members/"
ROLES_URL = "/api/v1/roles/"
AGENTS_URL = "/api/v1/agents/"
CONVERSATIONS_URL = "/api/v1/conversations/"
TICKETS_URL = "/api/v1/support/tickets/"
ESCALATIONS_URL = "/api/v1/escalations/"
APPROVALS_URL = "/api/v1/approvals/"
AUTHORIZATION_EVENTS_URL = "/api/v1/audit/authorization-events/"
DOMAIN_EVENTS_URL = "/api/v1/audit/domain-events/"


def member_url(public_id, action=""):
    """URL of one member, or of one of its actions such as `suspend/`."""
    base = f"{MEMBERS_URL}{public_id}/"
    return f"{base}{action}" if action else base


def role_url(public_id, action=""):
    base = f"{ROLES_URL}{public_id}/"
    return f"{base}{action}" if action else base


def agent_url(public_id, action=""):
    base = f"{AGENTS_URL}{public_id}/"
    return f"{base}{action}" if action else base


def conversation_url(public_id, action=""):
    base = f"{CONVERSATIONS_URL}{public_id}/"
    return f"{base}{action}" if action else base


def escalation_url(public_id):
    return f"{ESCALATIONS_URL}{public_id}/"


def approval_url(public_id, action=""):
    return f"{APPROVALS_URL}{public_id}/{action}"


def make_staff(organisation, email, *permission_keys, scope="tenant"):
    """An active member holding exactly the given permission keys at `scope`."""
    member = make_member(organisation, email)
    for key in permission_keys:
        grant_permission(organisation, member, key, scope=scope)
    return member


def ticket_url(public_id):
    return f"{TICKETS_URL}{public_id}/"


def make_org(name="Acme Retail", slug=None):
    slug = slug or f"org-{uuid.uuid4().hex[:10]}"
    return apps.get_model("organisations", "Organisation").objects.create(name=name, slug=slug)


def make_user(email):
    return apps.get_model("user", "User").objects.create_user(email=email, password=PASSWORD)


def make_member(organisation, email, status="active"):
    """An organisation membership for a new user, in the given status."""
    membership_model = apps.get_model("organisations", "OrganisationMembership")
    return membership_model.objects.create(
        organisation=organisation,
        user=make_user(email),
        status=status,
        joined_at=timezone.now(),
    )


def make_owner(organisation, email):
    """An active protected owner (3.12) holding every catalogue permission at tenant scope.

    One role carries all grants, as the owner system role does (permissions/roles.py),
    so owner tests exercise the rule under test rather than a missing grant.
    """
    membership = make_member(organisation, email)
    role = apps.get_model("permissions", "TenantRole").objects.create(
        organisation=organisation,
        name="Test owner",
        role_key=f"test-owner-{uuid.uuid4().hex[:8]}",
        is_system=True,
    )
    grant_model = apps.get_model("permissions", "RolePermissionGrant")
    grant_model.objects.bulk_create(
        [
            grant_model(
                organisation=organisation, role=role, permission=permission, data_scope="tenant"
            )
            for permission in apps.get_model("permissions", "PermissionDefinition").objects.all()
        ]
    )
    apps.get_model("permissions", "MembershipRole").objects.create(
        organisation=organisation, membership=membership, role=role
    )
    apps.get_model("organisations", "OrganisationOwnership").objects.create(
        organisation=organisation,
        membership=membership,
        status="active",
    )
    return membership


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


def signed_in_client(user):
    """A browser-like client: CSRF enforced, logged in through the real login endpoint.

    Login rotates the CSRF cookie, so the header is set again from the cookie after
    the login succeeds.
    """
    client = APIClient(enforce_csrf_checks=True)
    client.get(reverse("auth-csrf"))
    client.defaults["HTTP_X_CSRFTOKEN"] = client.cookies["csrftoken"].value
    response = client.post(
        reverse("auth-login"),
        {"email": user.email, "password": PASSWORD},
        format="json",
    )
    assert response.status_code == 200, response.content
    client.defaults["HTTP_X_CSRFTOKEN"] = client.cookies["csrftoken"].value
    return client


def acting_as(client, organisation):
    """Send every later request in the active organisation, via the tenant header."""
    client.defaults["HTTP_X_ORGANISATION_ID"] = str(organisation.public_id)
    return client
