"""Task 3.14 — organisation list, selection and capabilities API (RED).

Covers API1–API4 and API7 from the consolidated Phase 3 proposal. Written before the
API code exists (CLAUDE.md section 4, step 4). The routes are not wired yet, so every
case is expected to fail (404) until the owner incorporates the views.
"""

import uuid

import pytest
from django.apps import apps

from organisations.middleware import ACTIVE_ORG_SESSION_KEY
from organisations.tests.api_helpers import (
    ACCEPT_URL,
    CAPABILITIES_URL,
    INVITATIONS_URL,
    MEMBERS_URL,
    ORGANISATIONS_URL,
    SELECT_URL,
    acting_as,
    signed_in_client,
)
from organisations.tests.helpers import grant_permission, make_member, make_org

# API3: one identical body for unknown, non-member, and inactive targets (no existence leak).
NOT_FOUND_BODY = {"detail": "Organisation not found.", "code": "not_found"}


def _send(client, method, url):
    if method == "get":
        return client.get(url)
    return client.post(url, {}, format="json")


def _denied_select_case(case):
    """Return (caller user, organisation id) for one case that select must refuse."""
    if case == "unknown":
        caller = make_member(make_org(), "caller@example.com")
        return caller.user, str(uuid.uuid4())
    if case == "non_member":
        caller = make_member(make_org(), "caller@example.com")
        other = make_org("Globex", "globex")
        return caller.user, str(other.public_id)
    if case == "suspended_organisation":
        org = make_org("Hooli", "hooli", status="suspended")
        caller = make_member(org, "caller@example.com")
        return caller.user, str(org.public_id)
    org = make_org()
    caller = make_member(org, "caller@example.com", status="suspended")
    return caller.user, str(org.public_id)


# --- API1 / API7: authentication and status codes -------------------------------


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("method", "url"),
    [
        ("get", ORGANISATIONS_URL),
        ("post", SELECT_URL),
        ("get", CAPABILITIES_URL),
        ("get", MEMBERS_URL),
        ("post", INVITATIONS_URL),
        ("post", ACCEPT_URL),
    ],
)
def test_anonymous_requests_are_refused_with_403(api, method, url):
    response = _send(api, method, url)
    assert response.status_code == 403
    assert "detail" in response.json()


# --- API2: list the caller's memberships ----------------------------------------


@pytest.mark.django_db
def test_list_returns_only_the_callers_memberships():
    acme = make_org("Acme Retail", "acme-retail")
    globex = make_org("Globex", "globex")
    caller = make_member(acme, "caller@example.com")
    apps.get_model("organisations", "OrganisationMembership").objects.create(
        organisation=globex, user=caller.user, status="active"
    )
    make_member(make_org("Initech", "initech"), "someone-else@example.com")

    response = signed_in_client(caller.user).get(ORGANISATIONS_URL)

    assert response.status_code == 200
    body = response.json()
    assert {item["organisation_id"] for item in body} == {
        str(acme.public_id),
        str(globex.public_id),
    }
    for item in body:
        assert {"name", "slug", "organisation_status", "membership_status", "joined_at"} <= set(
            item
        )


# --- API3: select requires an active membership in an active organisation ----------


@pytest.mark.django_db
def test_select_active_membership_sets_the_session_and_returns_capabilities():
    org = make_org()
    member = make_member(org, "member@example.com")
    grant_permission(org, member, "members.view")
    client = signed_in_client(member.user)

    response = client.post(SELECT_URL, {"organisation_id": str(org.public_id)}, format="json")

    assert response.status_code == 200
    assert "members.view" in response.json()["permissions"]
    assert client.session[ACTIVE_ORG_SESSION_KEY] == org.pk


@pytest.mark.django_db
@pytest.mark.parametrize(
    "case",
    ["unknown", "non_member", "suspended_organisation", "suspended_membership"],
)
def test_select_refuses_every_ineligible_target_with_one_identical_not_found(case):
    user, organisation_id = _denied_select_case(case)
    client = signed_in_client(user)

    response = client.post(SELECT_URL, {"organisation_id": organisation_id}, format="json")

    assert response.status_code == 404
    assert response.json() == NOT_FOUND_BODY
    assert ACTIVE_ORG_SESSION_KEY not in client.session


# --- API4: capabilities -------------------------------------------------------------


@pytest.mark.django_db
def test_capabilities_returns_the_document_for_the_active_membership():
    org = make_org()
    member = make_member(org, "member@example.com")
    grant_permission(org, member, "members.view")
    client = acting_as(signed_in_client(member.user), org)

    response = client.get(CAPABILITIES_URL)

    assert response.status_code == 200
    assert "members.view" in response.json()["permissions"]


@pytest.mark.django_db
def test_capabilities_refuses_a_caller_with_no_active_membership_in_the_header_org():
    acme = make_org("Acme Retail", "acme-retail")
    globex = make_org("Globex", "globex")
    member = make_member(acme, "member@example.com")
    client = acting_as(signed_in_client(member.user), globex)

    response = client.get(CAPABILITIES_URL)

    assert response.status_code == 403


# --- API7: CSRF on mutations --------------------------------------------------------


@pytest.mark.django_db
def test_select_without_a_csrf_token_is_refused_and_sets_no_session():
    org = make_org()
    member = make_member(org, "member@example.com")
    client = signed_in_client(member.user)
    del client.defaults["HTTP_X_CSRFTOKEN"]

    response = client.post(SELECT_URL, {"organisation_id": str(org.public_id)}, format="json")

    assert response.status_code == 403
    assert ACTIVE_ORG_SESSION_KEY not in client.session
