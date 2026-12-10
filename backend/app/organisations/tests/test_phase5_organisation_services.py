"""Coverage tests for organisations/organisation_services.py and membership_services.py (Task 5.02, 5.03).

Covers the database-race branch of create_organisation and the outsider refusal in
reinstate_membership.
"""

from unittest import mock

import pytest
from django.apps import apps
from django.db import IntegrityError

from core.exceptions import DomainConflictError, DomainPermissionError
from core.tests.api_test_helpers import make_member, make_org, make_user
from organisations.membership_services import reinstate_membership
from organisations.organisation_services import create_organisation


@pytest.mark.django_db
def test_create_organisation_maps_a_database_race_on_the_slug_to_a_conflict():
    creator = make_user("founder@example.com")

    with mock.patch.object(
        apps.get_model("organisations", "Organisation").objects,
        "create",
        side_effect=IntegrityError,
    ):
        with pytest.raises(DomainConflictError) as excinfo:
            create_organisation(name="Race", slug="race-co", creator=creator)

    assert excinfo.value.code == "conflict"


@pytest.mark.django_db
def test_reinstate_membership_refuses_an_actor_who_is_not_a_member():
    org = make_org()
    target = make_member(org, "target@example.com", status="suspended")
    outsider = make_user("outsider@example.com")

    with pytest.raises(DomainPermissionError):
        reinstate_membership(organisation=org, membership=target, actor=outsider)

    target.refresh_from_db()
    assert target.status == "suspended"
