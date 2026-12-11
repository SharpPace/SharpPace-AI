"""Test helpers for the integrations API tests. Reuses core.tests.api_test_helpers."""

from django.apps import apps

from core.tests.api_test_helpers import (
    acting_as,
    grant_permission,
    make_member,
    make_org,
    make_owner,
    signed_in_client,
)
from integrations.tests.conftest import FAKE_KEY, FAKE_TOKEN

AVAILABLE_URL = "/api/v1/integrations/available/"
CONNECTIONS_URL = "/api/v1/integrations/connections/"

VALID_BODY = {
    "integration_type": FAKE_KEY,
    "name": "Main store",
    "config": {"store_url": "https://shop.example.com"},
    "credentials": {"api_token": FAKE_TOKEN},
}


def connection_url(public_id, action=""):
    base = f"{CONNECTIONS_URL}{public_id}/"
    return f"{base}{action}" if action else base


def connection_model():
    return apps.get_model("integrations", "IntegrationConnection")


def owner_client(org, email="owner@example.com"):
    owner = make_owner(org, email)
    return acting_as(signed_in_client(owner.user), org), owner


def member_client(org, email, permission_key=None):
    membership = make_member(org, email)
    if permission_key:
        grant_permission(org, membership, permission_key)
    return acting_as(signed_in_client(membership.user), org), membership


def connect(client, **override):
    body = {**VALID_BODY, **override}
    return client.post(CONNECTIONS_URL, body, format="json")


__all__ = [
    "AVAILABLE_URL",
    "CONNECTIONS_URL",
    "VALID_BODY",
    "acting_as",
    "connect",
    "connection_model",
    "connection_url",
    "make_org",
    "member_client",
    "owner_client",
]
