"""Client helpers for the organisation API tests (Task 3.14).

Login goes through the real `user` login endpoint, found by URL name. Importing
`user` code here would break the structure rule that domain apps do not import each
other. Plain functions, so test modules import them directly.
"""

from django.urls import reverse
from rest_framework.test import APIClient

from organisations.tests.helpers import PASSWORD

ORGANISATIONS_URL = "/api/v1/organisations/"
SELECT_URL = "/api/v1/organisations/select/"
CAPABILITIES_URL = "/api/v1/organisations/capabilities/"
MEMBERS_URL = "/api/v1/organisations/members/"
INVITATIONS_URL = "/api/v1/organisations/invitations/"
ACCEPT_URL = "/api/v1/organisations/invitations/accept/"


def revoke_url(public_id):
    return f"/api/v1/organisations/invitations/{public_id}/revoke/"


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
