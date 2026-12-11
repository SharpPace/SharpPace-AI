"""Task 5.10 - integration APIs (RED).

Encoded decisions:
- Platform-neutral: the available list is whatever providers are registered (empty in
  production until the first platform is chosen).
- Same conventions as the agent API (5.05): session auth + CSRF, tenant header, 404 for
  another tenant's object, paginated lists, no response envelope.
- connect creates a `pending` connection; validate is a separate call.
- Permissions: view -> integrations.view, connect -> integrations.connect,
  validate and rotate -> integrations.update, disconnect -> integrations.disconnect.
"""

import json

import pytest
from rest_framework.test import APIClient

from integrations.tests.conftest import FAKE_KEY, FAKE_TOKEN
from integrations.tests.helpers import (
    AVAILABLE_URL,
    CONNECTIONS_URL,
    VALID_BODY,
    connect,
    connection_model,
    connection_url,
    make_org,
    member_client,
    owner_client,
)

pytestmark = pytest.mark.django_db

RESPONSE_FIELDS = {
    "connection_id",
    "integration_type",
    "name",
    "status",
    "config",
    "credential_version",
    "last_validated_at",
    "last_successful_sync_at",
    "last_error_code",
    "last_error_at",
    "created_at",
}


# --- available ---------------------------------------------------------------------


def test_available_lists_registered_providers_with_field_names_only(fake_provider, store):
    client, _ = owner_client(make_org())
    response = client.get(AVAILABLE_URL)
    assert response.status_code == 200
    assert response.json() == {
        "results": [
            {
                "integration_type": FAKE_KEY,
                "display_name": "Fake store",
                "config_fields": ["store_url"],
                "credential_fields": ["api_token"],
            }
        ]
    }


def test_available_is_empty_when_no_platform_is_registered(store):
    from integrations import providers

    providers.clear_providers()
    client, _ = owner_client(make_org())
    assert client.get(AVAILABLE_URL).json() == {"results": []}


def test_available_requires_integrations_view(fake_provider, store):
    client, _ = member_client(make_org(), "nobody@example.com")
    assert client.get(AVAILABLE_URL).status_code == 403


# --- connect -----------------------------------------------------------------------


def test_connect_returns_201_pending_without_secrets(fake_provider, store):
    client, _ = owner_client(make_org())
    response = connect(client)
    assert response.status_code == 201, response.content
    body = response.json()
    assert set(body) == RESPONSE_FIELDS
    assert body["status"] == "pending"
    assert body["integration_type"] == FAKE_KEY
    assert body["config"] == VALID_BODY["config"]
    assert body["credential_version"] == 1
    assert FAKE_TOKEN not in response.content.decode()
    assert "credential_ref" not in body and "credentials" not in body


def test_connect_requires_integrations_connect(fake_provider, store):
    client, _ = member_client(make_org(), "viewer@example.com", "integrations.view")
    assert connect(client).status_code == 403
    assert connection_model().objects.count() == 0


def test_connect_with_connect_permission_succeeds(fake_provider, store):
    client, _ = member_client(make_org(), "connector@example.com", "integrations.connect")
    assert connect(client).status_code == 201


def test_connect_requires_authentication(fake_provider, store):
    assert APIClient().post(CONNECTIONS_URL, VALID_BODY, format="json").status_code in (401, 403)


def test_connect_enforces_csrf(fake_provider, store):
    org = make_org()
    client, owner = owner_client(org)
    client.defaults.pop("HTTP_X_CSRFTOKEN", None)
    assert client.post(CONNECTIONS_URL, VALID_BODY, format="json").status_code == 403
    assert connection_model().objects.count() == 0


@pytest.mark.parametrize(
    "override",
    [
        {"integration_type": "no_such_platform"},
        {"integration_type": ""},
        {"name": ""},
        {"name": "x" * 256},
        {"config": {}},
        {"config": {"store_url": "javascript:alert(1)"}},
        {"config": {"store_url": "https://x.example", "extra": "no"}},
        {"config": "string"},
        {"credentials": {}},
        {"credentials": {"api_token": ""}},
        {"credentials": {"api_token": "t", "extra": "no"}},
        {"credentials": "string"},
    ],
)
def test_connect_invalid_body_is_400_and_never_echoes_the_secret(fake_provider, store, override):
    client, _ = owner_client(make_org())
    response = connect(client, **override)
    assert response.status_code == 400
    assert FAKE_TOKEN not in response.content.decode()
    assert connection_model().objects.count() == 0


def test_connect_missing_fields_is_400(fake_provider, store):
    client, _ = owner_client(make_org())
    for key in ("integration_type", "name", "config", "credentials"):
        body = {k: v for k, v in VALID_BODY.items() if k != key}
        assert client.post(CONNECTIONS_URL, body, format="json").status_code == 400


@pytest.mark.parametrize(
    "field", ["organisation", "organisation_id", "status", "credential_ref", "credential_version"]
)
def test_connect_ignores_server_controlled_fields_in_the_body(fake_provider, store, field):
    org = make_org()
    other = make_org()
    client, _ = owner_client(org)
    value = {"organisation": other.pk, "organisation_id": other.pk}.get(field, "connected")
    response = connect(client, **{field: value})
    assert response.status_code == 201
    created = connection_model().objects.get()
    assert created.organisation_id == org.pk
    assert created.status == "pending"
    assert created.credential_version == 1
    assert "connected" not in created.credential_ref


def test_second_connection_of_the_same_type_is_409(fake_provider, store):
    client, _ = owner_client(make_org())
    assert connect(client).status_code == 201
    assert connect(client, name="Again").status_code == 409


def test_secret_store_outage_on_connect_is_503_and_generic(fake_provider, store, monkeypatch):
    from integrations.secret_store import SecretStoreError

    def boom(**_kwargs):
        raise SecretStoreError("arn:aws:iam::123456789012:role/x denied")

    monkeypatch.setattr(store, "put", boom)
    client, _ = owner_client(make_org())
    response = connect(client)
    assert response.status_code == 503
    assert "123456789012" not in response.content.decode()
    assert response.json()["code"] == "service_unavailable"


# --- list and retrieve -------------------------------------------------------------


def test_list_is_tenant_scoped_and_paginated(fake_provider, store):
    org_a, org_b = make_org(), make_org()
    client_a, _ = owner_client(org_a, "a@example.com")
    client_b, _ = owner_client(org_b, "b@example.com")
    connect(client_a)
    connect(client_b)
    response = client_a.get(CONNECTIONS_URL)
    assert response.status_code == 200
    body = response.json()
    assert {"count", "results"} <= set(body)
    assert body["count"] == 1
    assert set(body["results"][0]) == RESPONSE_FIELDS


def test_list_requires_integrations_view(fake_provider, store):
    client, _ = member_client(make_org(), "nobody@example.com")
    assert client.get(CONNECTIONS_URL).status_code == 403


def test_list_excludes_disconnected_unless_asked(fake_provider, store):
    client, _ = owner_client(make_org())
    created = connect(client).json()
    client.post(connection_url(created["connection_id"], "disconnect/"))
    assert client.get(CONNECTIONS_URL).json()["count"] == 0
    assert client.get(f"{CONNECTIONS_URL}?include_disconnected=true").json()["count"] == 1


def test_list_query_count_is_bounded(fake_provider, store, django_assert_max_num_queries):
    client, _ = owner_client(make_org())
    connect(client)
    with django_assert_max_num_queries(12):
        assert client.get(CONNECTIONS_URL).status_code == 200


def test_retrieve_returns_status_fields(fake_provider, store):
    client, _ = owner_client(make_org())
    created = connect(client).json()
    response = client.get(connection_url(created["connection_id"]))
    assert response.status_code == 200
    assert response.json()["status"] == "pending"
    assert set(response.json()) == RESPONSE_FIELDS


def test_retrieve_requires_integrations_view(fake_provider, store):
    org = make_org()
    owner, _ = owner_client(org)
    created = connect(owner).json()
    client, _ = member_client(org, "nobody@example.com")
    assert client.get(connection_url(created["connection_id"])).status_code == 403


def test_retrieve_another_tenants_connection_is_404(fake_provider, store):
    client_a, _ = owner_client(make_org(), "a@example.com")
    client_b, _ = owner_client(make_org(), "b@example.com")
    created = connect(client_a).json()
    assert client_b.get(connection_url(created["connection_id"])).status_code == 404


def test_retrieve_unknown_id_is_404(fake_provider, store):
    client, _ = owner_client(make_org())
    assert client.get(connection_url("00000000-0000-4000-8000-000000000000")).status_code == 404


# --- validate ----------------------------------------------------------------------


def test_validate_success(fake_provider, store):
    client, _ = owner_client(make_org())
    created = connect(client).json()
    response = client.post(connection_url(created["connection_id"], "validate/"))
    assert response.status_code == 200
    assert response.json()["status"] == "connected"
    assert response.json()["last_validated_at"] is not None


def test_validate_failure_is_200_with_error_state(fake_provider, store):
    fake_provider.outcome = "invalid_credentials"
    client, _ = owner_client(make_org())
    created = connect(client).json()
    response = client.post(connection_url(created["connection_id"], "validate/"))
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "error"
    assert body["last_error_code"] == "invalid_credentials"
    assert FAKE_TOKEN not in response.content.decode()


def test_validate_requires_integrations_update(fake_provider, store):
    org = make_org()
    owner, _ = owner_client(org)
    created = connect(owner).json()
    viewer, _ = member_client(org, "viewer@example.com", "integrations.view")
    assert viewer.post(connection_url(created["connection_id"], "validate/")).status_code == 403
    updater, _ = member_client(org, "updater@example.com", "integrations.update")
    assert updater.post(connection_url(created["connection_id"], "validate/")).status_code == 200


def test_validate_another_tenants_connection_is_404_and_calls_no_provider(fake_provider, store):
    client_a, _ = owner_client(make_org(), "a@example.com")
    client_b, _ = owner_client(make_org(), "b@example.com")
    created = connect(client_a).json()
    response = client_b.post(connection_url(created["connection_id"], "validate/"))
    assert response.status_code == 404
    assert fake_provider.calls == []


def test_validate_disconnected_is_400(fake_provider, store):
    client, _ = owner_client(make_org())
    created = connect(client).json()
    client.post(connection_url(created["connection_id"], "disconnect/"))
    assert client.post(connection_url(created["connection_id"], "validate/")).status_code == 400


# --- rotate ------------------------------------------------------------------------


def test_rotate_credentials(fake_provider, store):
    client, _ = owner_client(make_org())
    created = connect(client).json()
    client.post(connection_url(created["connection_id"], "validate/"))
    response = client.post(
        connection_url(created["connection_id"], "rotate-credentials/"),
        {"credentials": {"api_token": "tok-NEW-ROTATED-777"}},
        format="json",
    )
    assert response.status_code == 200
    body = response.json()
    assert body["credential_version"] == 2
    assert body["status"] == "pending"
    assert "tok-NEW-ROTATED-777" not in response.content.decode()


@pytest.mark.parametrize("body", [{}, {"credentials": {}}, {"credentials": {"api_token": ""}}])
def test_rotate_invalid_body_is_400(fake_provider, store, body):
    client, _ = owner_client(make_org())
    created = connect(client).json()
    response = client.post(
        connection_url(created["connection_id"], "rotate-credentials/"), body, format="json"
    )
    assert response.status_code == 400
    assert client.get(connection_url(created["connection_id"])).json()["credential_version"] == 1


def test_rotate_requires_integrations_update(fake_provider, store):
    org = make_org()
    owner, _ = owner_client(org)
    created = connect(owner).json()
    viewer, _ = member_client(org, "viewer@example.com", "integrations.view")
    response = viewer.post(
        connection_url(created["connection_id"], "rotate-credentials/"),
        {"credentials": {"api_token": "tok-x"}},
        format="json",
    )
    assert response.status_code == 403


def test_rotate_another_tenants_connection_is_404(fake_provider, store):
    client_a, _ = owner_client(make_org(), "a@example.com")
    client_b, _ = owner_client(make_org(), "b@example.com")
    created = connect(client_a).json()
    response = client_b.post(
        connection_url(created["connection_id"], "rotate-credentials/"),
        {"credentials": {"api_token": "tok-x"}},
        format="json",
    )
    assert response.status_code == 404


# --- disconnect --------------------------------------------------------------------


def test_disconnect(fake_provider, store):
    client, _ = owner_client(make_org())
    created = connect(client).json()
    response = client.post(connection_url(created["connection_id"], "disconnect/"))
    assert response.status_code == 200
    assert response.json()["status"] == "disconnected"
    assert store.count() == 0


def test_disconnect_requires_integrations_disconnect(fake_provider, store):
    org = make_org()
    owner, _ = owner_client(org)
    created = connect(owner).json()
    updater, _ = member_client(org, "updater@example.com", "integrations.update")
    assert updater.post(connection_url(created["connection_id"], "disconnect/")).status_code == 403
    assert store.count() == 1


def test_disconnect_another_tenants_connection_is_404_and_keeps_the_secret(fake_provider, store):
    client_a, _ = owner_client(make_org(), "a@example.com")
    client_b, _ = owner_client(make_org(), "b@example.com")
    created = connect(client_a).json()
    assert client_b.post(connection_url(created["connection_id"], "disconnect/")).status_code == 404
    assert store.count() == 1


def test_disconnect_twice_is_400(fake_provider, store):
    client, _ = owner_client(make_org())
    created = connect(client).json()
    client.post(connection_url(created["connection_id"], "disconnect/"))
    assert client.post(connection_url(created["connection_id"], "disconnect/")).status_code == 400


# --- method and route hygiene ------------------------------------------------------


@pytest.mark.parametrize("method", ["put", "patch", "delete"])
def test_connection_detail_is_read_only_over_http_verbs(fake_provider, store, method):
    client, _ = owner_client(make_org())
    created = connect(client).json()
    response = getattr(client, method)(connection_url(created["connection_id"]), {}, format="json")
    assert response.status_code == 405


def test_suspended_membership_is_refused(fake_provider, store):
    org = make_org()
    client, membership = owner_client(org)
    membership.status = "suspended"
    membership.save()
    assert client.get(CONNECTIONS_URL).status_code in (401, 403)


def test_secret_never_appears_in_any_response_across_the_lifecycle(fake_provider, store):
    client, _ = owner_client(make_org())
    seen = []
    created = connect(client)
    seen.append(created.content)
    cid = created.json()["connection_id"]
    seen.append(client.get(CONNECTIONS_URL).content)
    seen.append(client.get(connection_url(cid)).content)
    seen.append(client.post(connection_url(cid, "validate/")).content)
    seen.append(client.get(AVAILABLE_URL).content)
    assert all(FAKE_TOKEN not in chunk.decode() for chunk in seen)
    assert json.loads(seen[0])["connection_id"] == cid
