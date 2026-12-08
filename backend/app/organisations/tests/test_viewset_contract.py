"""Guard tests for the Task 3.14 hybrid refactor (task-3.14-viewset-refactor-proposal.md).

They pin three behaviours the change must keep: plain JSON list responses (no pagination
envelope) on both list endpoints, and a malformed invitation id resolving to a 404 at the
URL layer.
"""

import pytest

from organisations.tests.api_helpers import (
    MEMBERS_URL,
    ORGANISATIONS_URL,
    acting_as,
    revoke_url,
    signed_in_client,
)
from organisations.tests.helpers import (
    grant_members_invite,
    grant_permission,
    make_member,
    make_org,
)


@pytest.mark.django_db
def test_organisation_list_is_a_plain_json_list_not_a_paginated_envelope():
    org = make_org()
    member = make_member(org, "member@example.com")

    response = signed_in_client(member.user).get(ORGANISATIONS_URL)

    assert response.status_code == 200
    assert isinstance(response.json(), list)


@pytest.mark.django_db
def test_member_list_is_a_plain_json_list_not_a_paginated_envelope():
    org = make_org()
    viewer = make_member(org, "viewer@example.com")
    grant_permission(org, viewer, "members.view")
    client = acting_as(signed_in_client(viewer.user), org)

    response = client.get(MEMBERS_URL)

    assert response.status_code == 200
    assert isinstance(response.json(), list)


@pytest.mark.django_db
def test_revoke_with_a_malformed_invitation_id_is_a_url_level_404():
    org = make_org()
    inviter = make_member(org, "inviter@example.com")
    grant_members_invite(org, inviter)
    client = acting_as(signed_in_client(inviter.user), org)

    response = client.post(revoke_url("not-a-uuid"), {}, format="json")

    assert response.status_code == 404
