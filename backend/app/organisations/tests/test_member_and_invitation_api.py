"""Task 3.14 — member list and invitation API (RED).

Covers API5 and API6 from the consolidated Phase 3 proposal. Written before the API
code exists (CLAUDE.md section 4, step 4). The routes are not wired yet, so every case
is expected to fail until the owner incorporates the views.
"""

import pytest
from django.apps import apps

from organisations.services import create_invitation
from organisations.tests.api_helpers import (
    ACCEPT_URL,
    INVITATIONS_URL,
    MEMBERS_URL,
    acting_as,
    revoke_url,
    signed_in_client,
)
from organisations.tests.helpers import (
    grant_members_invite,
    grant_permission,
    make_member,
    make_org,
    make_user,
)


def _invitation_model():
    return apps.get_model("organisations", "OrganisationInvitation")


# --- API5: member list, tenant and own scope ----------------------------------------


@pytest.mark.django_db
def test_members_requires_the_members_view_permission():
    org = make_org()
    member = make_member(org, "member@example.com")
    client = acting_as(signed_in_client(member.user), org)

    response = client.get(MEMBERS_URL)

    assert response.status_code == 403


@pytest.mark.django_db
def test_members_at_tenant_scope_lists_the_whole_organisation_and_no_other_tenant():
    org = make_org("Acme Retail", "acme-retail")
    viewer = make_member(org, "viewer@example.com")
    colleague = make_member(org, "colleague@example.com")
    grant_permission(org, viewer, "members.view", scope="tenant")
    outsider = make_member(make_org("Globex", "globex"), "outsider@example.com")
    client = acting_as(signed_in_client(viewer.user), org)

    response = client.get(MEMBERS_URL)

    assert response.status_code == 200
    ids = {item["membership_id"] for item in response.json()}
    assert ids == {str(viewer.public_id), str(colleague.public_id)}
    assert str(outsider.public_id) not in ids


@pytest.mark.django_db
def test_members_at_own_scope_returns_only_the_callers_row():
    org = make_org()
    viewer = make_member(org, "viewer@example.com")
    make_member(org, "colleague@example.com")
    grant_permission(org, viewer, "members.view", scope="own")
    client = acting_as(signed_in_client(viewer.user), org)

    response = client.get(MEMBERS_URL)

    assert response.status_code == 200
    assert [item["membership_id"] for item in response.json()] == [str(viewer.public_id)]


# --- API6: invitations --------------------------------------------------------------


@pytest.mark.django_db
def test_create_invitation_returns_the_token_once_with_no_store_headers():
    org = make_org()
    inviter = make_member(org, "inviter@example.com")
    grant_members_invite(org, inviter)
    client = acting_as(signed_in_client(inviter.user), org)

    response = client.post(INVITATIONS_URL, {"email": "new@example.com"}, format="json")

    assert response.status_code == 201
    assert response["Cache-Control"] == "no-store"
    assert response["Pragma"] == "no-cache"
    raw_token = response.json()["token"]
    stored = _invitation_model().objects.get(public_id=response.json()["invitation_id"])
    assert stored.token_hash != raw_token


@pytest.mark.django_db
def test_create_invitation_is_refused_without_members_invite():
    org = make_org()
    member = make_member(org, "member@example.com")
    client = acting_as(signed_in_client(member.user), org)

    response = client.post(INVITATIONS_URL, {"email": "new@example.com"}, format="json")

    assert response.status_code == 403


@pytest.mark.django_db
def test_accept_invitation_creates_an_active_membership_for_the_invited_user():
    org = make_org()
    inviter = make_member(org, "inviter@example.com")
    grant_members_invite(org, inviter)
    _, raw_token = create_invitation(
        organisation=org, inviter=inviter.user, email="new@example.com"
    )
    invitee = make_user("new@example.com")
    client = signed_in_client(invitee)

    response = client.post(ACCEPT_URL, {"token": raw_token}, format="json")

    assert response.status_code == 201
    assert response.json()["membership_status"] == "active"
    assert response.json()["organisation_id"] == str(org.public_id)


@pytest.mark.django_db
def test_accept_invitation_for_a_different_account_is_refused():
    org = make_org()
    inviter = make_member(org, "inviter@example.com")
    grant_members_invite(org, inviter)
    _, raw_token = create_invitation(
        organisation=org, inviter=inviter.user, email="new@example.com"
    )
    stranger = make_user("stranger@example.com")
    client = signed_in_client(stranger)

    response = client.post(ACCEPT_URL, {"token": raw_token}, format="json")

    assert response.status_code == 403


@pytest.mark.django_db
def test_accept_with_an_unknown_token_is_refused():
    invitee = make_user("new@example.com")
    client = signed_in_client(invitee)

    response = client.post(ACCEPT_URL, {"token": "not-a-real-token"}, format="json")

    assert response.status_code == 400


@pytest.mark.django_db
def test_revoke_invitation_returns_no_content_and_marks_it_revoked():
    org = make_org()
    inviter = make_member(org, "inviter@example.com")
    grant_members_invite(org, inviter)
    invitation, _ = create_invitation(
        organisation=org, inviter=inviter.user, email="new@example.com"
    )
    client = acting_as(signed_in_client(inviter.user), org)

    response = client.post(revoke_url(invitation.public_id), {}, format="json")

    assert response.status_code == 204
    invitation.refresh_from_db()
    assert invitation.status == "revoked"


@pytest.mark.django_db
def test_revoke_of_a_foreign_tenant_invitation_is_not_found_like_a_missing_one():
    acme = make_org("Acme Retail", "acme-retail")
    actor = make_member(acme, "actor@example.com")
    grant_members_invite(acme, actor)
    globex = make_org("Globex", "globex")
    globex_owner = make_member(globex, "owner@example.com")
    grant_members_invite(globex, globex_owner)
    foreign, _ = create_invitation(
        organisation=globex, inviter=globex_owner.user, email="new@example.com"
    )
    client = acting_as(signed_in_client(actor.user), acme)

    foreign_response = client.post(revoke_url(foreign.public_id), {}, format="json")
    missing_response = client.post(
        revoke_url("00000000-0000-4000-8000-000000000000"), {}, format="json"
    )

    assert foreign_response.status_code == 404
    assert foreign_response.json()["code"] == "not_found"
    assert foreign_response.json() == missing_response.json()
    foreign.refresh_from_db()
    assert foreign.status == "pending"


@pytest.mark.django_db
def test_revoke_is_refused_without_members_invite():
    org = make_org()
    inviter = make_member(org, "inviter@example.com")
    grant_members_invite(org, inviter)
    invitation, _ = create_invitation(
        organisation=org, inviter=inviter.user, email="new@example.com"
    )
    plain = make_member(org, "plain@example.com")
    client = acting_as(signed_in_client(plain.user), org)

    response = client.post(revoke_url(invitation.public_id), {}, format="json")

    assert response.status_code == 403
