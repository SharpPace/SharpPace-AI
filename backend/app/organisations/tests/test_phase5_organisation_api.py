"""Task 5.02 and 5.03 — organisation and membership API (RED).

Written before the code exists (CLAUDE.md section 4, step 4). Every case is expected
to fail until the owner incorporates the code described in
docs/engineering/proposals/phase-05-consolidated-proposal.md.

Decisions these tests encode (owner-approved 2026-12-10):
- P5-E1: errors are {"detail", "code"} for domain errors. DRF's own 403 responses
  carry only "detail". Successes are plain serializer data.
- O-1: no organisation settings endpoint in Phase 5.
- O-2: membership PATCH accepts {"status": "active"} only, to reinstate a suspended
  member. Any other value is a 400; any other starting state is a 409.
- Organisation profile update is gated on active ownership, not on a catalogue key:
  the catalogue has no organisation-profile permission.
"""

import pytest
from django.apps import apps
from rest_framework.test import APIClient

from core.tests.api_test_helpers import (
    CURRENT_ORGANISATION_URL,
    MEMBERS_URL,
    ORGANISATIONS_URL,
    acting_as,
    grant_permission,
    make_member,
    make_org,
    make_owner,
    make_user,
    member_url,
    signed_in_client,
)


def _membership(public_id):
    return apps.get_model("organisations", "OrganisationMembership").objects.get(
        public_id=public_id
    )


def _organisation(public_id):
    return apps.get_model("organisations", "Organisation").objects.get(public_id=public_id)


# --- 5.02: create organisation -----------------------------------------------------


@pytest.mark.django_db
def test_create_organisation_requires_authentication():
    response = APIClient(enforce_csrf_checks=True).post(
        ORGANISATIONS_URL, {"name": "Acme", "slug": "acme"}, format="json"
    )

    assert response.status_code == 403


@pytest.mark.django_db
def test_create_organisation_makes_the_caller_an_active_owner():
    user = make_user("founder@example.com")
    client = signed_in_client(user)

    response = client.post(ORGANISATIONS_URL, {"name": "Acme", "slug": "acme"}, format="json")

    assert response.status_code == 201
    body = response.json()
    assert body["name"] == "Acme"
    assert body["slug"] == "acme"
    organisation = _organisation(body["organisation_id"])
    membership = apps.get_model("organisations", "OrganisationMembership").objects.get(
        organisation=organisation, user=user
    )
    assert membership.status == "active"
    assert (
        apps.get_model("organisations", "OrganisationOwnership")
        .objects.filter(organisation=organisation, membership=membership, status="active")
        .exists()
    )


@pytest.mark.django_db
def test_create_organisation_instantiates_the_system_roles():
    user = make_user("roles@example.com")

    response = signed_in_client(user).post(
        ORGANISATIONS_URL, {"name": "Roles Co", "slug": "roles-co"}, format="json"
    )

    organisation = _organisation(response.json()["organisation_id"])
    keys = set(
        apps.get_model("permissions", "TenantRole")
        .objects.filter(organisation=organisation, is_system=True)
        .values_list("role_key", flat=True)
    )
    assert {"owner", "administrator", "manager", "support_agent", "analyst"} <= keys


@pytest.mark.django_db
def test_create_organisation_rejects_a_slug_already_in_use_case_insensitively():
    make_org(name="First", slug="acme")
    user = make_user("dup@example.com")

    response = signed_in_client(user).post(
        ORGANISATIONS_URL, {"name": "Second", "slug": "ACME"}, format="json"
    )

    assert response.status_code == 409
    assert response.json()["code"] == "conflict"


@pytest.mark.django_db
def test_create_organisation_rejects_a_missing_name_with_a_field_error():
    user = make_user("noname@example.com")

    response = signed_in_client(user).post(ORGANISATIONS_URL, {"slug": "x"}, format="json")

    assert response.status_code == 400
    assert "name" in response.json()


@pytest.mark.django_db
def test_create_organisation_ignores_forged_status_and_creator_fields():
    user = make_user("forger@example.com")
    other = make_user("other@example.com")

    response = signed_in_client(user).post(
        ORGANISATIONS_URL,
        {"name": "Forge", "slug": "forge", "status": "suspended", "created_by": other.pk},
        format="json",
    )

    organisation = _organisation(response.json()["organisation_id"])
    assert organisation.status == "active"
    assert organisation.created_by_id == user.pk


# --- 5.02: retrieve and update the active organisation -----------------------------


@pytest.mark.django_db
def test_retrieve_current_organisation_returns_the_active_tenant():
    org = make_org(name="Acme Retail", slug="acme-retail")
    member = make_member(org, "member@example.com")

    response = acting_as(signed_in_client(member.user), org).get(CURRENT_ORGANISATION_URL)

    assert response.status_code == 200
    assert response.json()["name"] == "Acme Retail"
    assert response.json()["organisation_id"] == str(org.public_id)


@pytest.mark.django_db
def test_retrieve_current_organisation_refuses_a_non_member():
    org = make_org(name="Acme Retail", slug="acme-retail")
    outsider = make_user("outsider@example.com")

    response = acting_as(signed_in_client(outsider), org).get(CURRENT_ORGANISATION_URL)

    assert response.status_code == 403
    assert "Acme Retail" not in response.content.decode()


@pytest.mark.django_db
def test_retrieve_current_organisation_with_a_foreign_header_is_refused():
    own = make_org(name="Own", slug="own-co")
    foreign = make_org(name="Foreign Secret", slug="foreign-co")
    member = make_member(own, "member@example.com")

    response = acting_as(signed_in_client(member.user), foreign).get(CURRENT_ORGANISATION_URL)

    assert response.status_code == 403
    assert "Foreign Secret" not in response.content.decode()


@pytest.mark.django_db
def test_update_current_organisation_requires_active_ownership():
    org = make_org(name="Acme Retail", slug="acme-retail")
    manager = make_member(org, "manager@example.com")
    grant_permission(org, manager, "members.update")

    response = acting_as(signed_in_client(manager.user), org).patch(
        CURRENT_ORGANISATION_URL, {"name": "Renamed"}, format="json"
    )

    assert response.status_code == 403
    org.refresh_from_db()
    assert org.name == "Acme Retail"


@pytest.mark.django_db
def test_owner_can_rename_the_current_organisation():
    org = make_org(name="Acme Retail", slug="acme-retail")
    owner = make_owner(org, "owner@example.com")

    response = acting_as(signed_in_client(owner.user), org).patch(
        CURRENT_ORGANISATION_URL, {"name": "Acme Stores"}, format="json"
    )

    assert response.status_code == 200
    assert response.json()["name"] == "Acme Stores"


@pytest.mark.django_db
def test_update_current_organisation_ignores_status_and_slug_in_the_payload():
    org = make_org(name="Acme Retail", slug="acme-retail")
    owner = make_owner(org, "owner@example.com")

    response = acting_as(signed_in_client(owner.user), org).patch(
        CURRENT_ORGANISATION_URL,
        {"name": "Acme Stores", "status": "suspended", "slug": "hijacked"},
        format="json",
    )

    assert response.status_code == 200
    org.refresh_from_db()
    assert org.status == "active"
    assert org.slug == "acme-retail"


@pytest.mark.django_db
def test_update_current_organisation_rejects_a_blank_name():
    org = make_org(name="Acme Retail", slug="acme-retail")
    owner = make_owner(org, "owner@example.com")

    response = acting_as(signed_in_client(owner.user), org).patch(
        CURRENT_ORGANISATION_URL, {"name": "   "}, format="json"
    )

    assert response.status_code == 400
    assert "name" in response.json()


# --- 5.03: retrieve members ---------------------------------------------------------


@pytest.mark.django_db
def test_retrieve_member_returns_a_member_of_the_active_tenant():
    org = make_org()
    viewer = make_member(org, "viewer@example.com")
    grant_permission(org, viewer, "members.view")
    target = make_member(org, "target@example.com")

    response = acting_as(signed_in_client(viewer.user), org).get(member_url(target.public_id))

    assert response.status_code == 200
    assert response.json()["membership_id"] == str(target.public_id)
    assert response.json()["status"] == "active"


@pytest.mark.django_db
def test_retrieve_member_from_another_tenant_is_404_not_403():
    org = make_org(name="Own", slug="own-co")
    other = make_org(name="Other", slug="other-co")
    viewer = make_member(org, "viewer@example.com")
    grant_permission(org, viewer, "members.view")
    foreign = make_member(other, "foreign@example.com")

    response = acting_as(signed_in_client(viewer.user), org).get(member_url(foreign.public_id))

    assert response.status_code == 404
    assert response.json()["code"] == "not_found"
    assert "foreign@example.com" not in response.content.decode()


@pytest.mark.django_db
def test_retrieve_member_requires_members_view():
    org = make_org()
    plain = make_member(org, "plain@example.com")
    target = make_member(org, "target@example.com")

    response = acting_as(signed_in_client(plain.user), org).get(member_url(target.public_id))

    assert response.status_code == 403


# --- 5.03: suspend, remove and reinstate -------------------------------------------


@pytest.mark.django_db
def test_suspend_member_sets_status_and_bumps_the_authorization_version():
    org = make_org()
    actor = make_member(org, "actor@example.com")
    grant_permission(org, actor, "members.suspend")
    target = make_member(org, "target@example.com")
    before = target.authorization_version

    response = acting_as(signed_in_client(actor.user), org).post(
        member_url(target.public_id, "suspend/")
    )

    assert response.status_code == 200
    target = _membership(target.public_id)
    assert target.status == "suspended"
    assert target.authorization_version == before + 1


@pytest.mark.django_db
def test_suspend_member_requires_members_suspend():
    org = make_org()
    actor = make_member(org, "actor@example.com")
    grant_permission(org, actor, "members.view")
    target = make_member(org, "target@example.com")

    response = acting_as(signed_in_client(actor.user), org).post(
        member_url(target.public_id, "suspend/")
    )

    assert response.status_code == 403
    assert _membership(target.public_id).status == "active"


@pytest.mark.django_db
def test_suspending_the_last_owner_is_a_conflict():
    org = make_org()
    owner = make_owner(org, "owner@example.com")
    grant_permission(org, owner, "members.suspend")

    response = acting_as(signed_in_client(owner.user), org).post(
        member_url(owner.public_id, "suspend/")
    )

    assert response.status_code == 409
    assert response.json()["code"] == "conflict"
    assert _membership(owner.public_id).status == "active"


@pytest.mark.django_db
def test_suspending_an_already_suspended_member_is_a_conflict():
    org = make_org()
    actor = make_member(org, "actor@example.com")
    grant_permission(org, actor, "members.suspend")
    target = make_member(org, "target@example.com", status="suspended")

    response = acting_as(signed_in_client(actor.user), org).post(
        member_url(target.public_id, "suspend/")
    )

    assert response.status_code == 409


@pytest.mark.django_db
def test_a_suspended_member_loses_access_to_the_tenant():
    org = make_org()
    actor = make_member(org, "actor@example.com")
    grant_permission(org, actor, "members.suspend")
    target = make_member(org, "target@example.com")
    target_client = acting_as(signed_in_client(target.user), org)
    assert target_client.get(CURRENT_ORGANISATION_URL).status_code == 200

    acting_as(signed_in_client(actor.user), org).post(member_url(target.public_id, "suspend/"))

    assert target_client.get(CURRENT_ORGANISATION_URL).status_code == 403


@pytest.mark.django_db
def test_remove_member_revokes_the_membership():
    org = make_org()
    actor = make_member(org, "actor@example.com")
    grant_permission(org, actor, "members.remove")
    target = make_member(org, "target@example.com")

    response = acting_as(signed_in_client(actor.user), org).post(
        member_url(target.public_id, "remove/")
    )

    assert response.status_code == 204
    assert _membership(target.public_id).status == "revoked"


@pytest.mark.django_db
def test_reinstate_a_suspended_member_with_status_active():
    org = make_org()
    actor = make_member(org, "actor@example.com")
    grant_permission(org, actor, "members.update")
    target = make_member(org, "target@example.com", status="suspended")

    response = acting_as(signed_in_client(actor.user), org).patch(
        member_url(target.public_id), {"status": "active"}, format="json"
    )

    assert response.status_code == 200
    assert _membership(target.public_id).status == "active"


@pytest.mark.django_db
def test_reinstate_requires_members_update():
    org = make_org()
    actor = make_member(org, "actor@example.com")
    grant_permission(org, actor, "members.suspend")
    target = make_member(org, "target@example.com", status="suspended")

    response = acting_as(signed_in_client(actor.user), org).patch(
        member_url(target.public_id), {"status": "active"}, format="json"
    )

    assert response.status_code == 403
    assert _membership(target.public_id).status == "suspended"


@pytest.mark.django_db
def test_reinstate_an_active_member_is_a_conflict():
    org = make_org()
    actor = make_member(org, "actor@example.com")
    grant_permission(org, actor, "members.update")
    target = make_member(org, "target@example.com")

    response = acting_as(signed_in_client(actor.user), org).patch(
        member_url(target.public_id), {"status": "active"}, format="json"
    )

    assert response.status_code == 409


@pytest.mark.django_db
@pytest.mark.parametrize("status", ["revoked", "expired", "suspended", "bogus"])
def test_member_patch_accepts_only_the_active_status(status):
    org = make_org()
    actor = make_member(org, "actor@example.com")
    grant_permission(org, actor, "members.update")
    target = make_member(org, "target@example.com", status="suspended")

    response = acting_as(signed_in_client(actor.user), org).patch(
        member_url(target.public_id), {"status": status}, format="json"
    )

    assert response.status_code == 400
    assert _membership(target.public_id).status == "suspended"


@pytest.mark.django_db
def test_member_actions_on_a_foreign_member_are_404():
    org = make_org(name="Own", slug="own-co")
    other = make_org(name="Other", slug="other-co")
    actor = make_member(org, "actor@example.com")
    grant_permission(org, actor, "members.suspend")
    foreign = make_member(other, "foreign@example.com")

    response = acting_as(signed_in_client(actor.user), org).post(
        member_url(foreign.public_id, "suspend/")
    )

    assert response.status_code == 404
    assert response.json()["code"] == "not_found"
    assert _membership(foreign.public_id).status == "active"


@pytest.mark.django_db
def test_members_list_is_unchanged_for_a_viewer():
    org = make_org()
    viewer = make_member(org, "viewer@example.com")
    grant_permission(org, viewer, "members.view")

    response = acting_as(signed_in_client(viewer.user), org).get(MEMBERS_URL)

    assert response.status_code == 200
