"""Shared fixtures for permissions tests (Tasks 3.04 onward).

Tenants are created through the model registry (`apps.get_model`), not by
importing `organisations.models`. Domain apps may not import each other:
`core/tests/test_app_structure.py` scans every `.py` file under a domain app,
tests included, for cross-app imports.
"""

import itertools

import pytest
from django.apps import apps
from django.contrib.auth import get_user_model


@pytest.fixture
def make_org(db):
    organisation_model = apps.get_model("organisations", "Organisation")

    def _make(name="Acme Retail", slug="acme-retail"):
        return organisation_model.objects.create(name=name, slug=slug)

    return _make


PASSWORD = "Correct-Horse-9-battery"  # noqa: S105 - test fixture


@pytest.fixture
def make_member(db):
    membership_model = apps.get_model("organisations", "OrganisationMembership")
    user_model = get_user_model()
    counter = itertools.count(1)

    def _make(organisation, status="active"):
        user = user_model.objects.create_user(
            email=f"member{next(counter)}@example.com", password=PASSWORD
        )
        return membership_model.objects.create(organisation=organisation, user=user, status=status)

    return _make


@pytest.fixture
def system_roles(db):
    def _make(organisation):
        from permissions.services import instantiate_system_roles  # noqa: PLC0415

        return {role.role_key: role for role in instantiate_system_roles(organisation)}

    return _make
