"""Task 8.09 - signed internal integration lookup used by the agent's tool validator (RED).

GET /api/v1/integrations/internal/organisations/<org public id>/resolve/<type>/

Encoded decisions (owner, 2026-12-11): the agent asks Django per call. The answer holds
connection id, type, status and non-secret config only. Anything that is not a live,
connected integration is `available: false` with the same shape, including an unknown
organisation (no existence oracle). Credentials never leave Django.
"""

import hashlib
import hmac
import time
import uuid

import pytest
from django.test import override_settings
from rest_framework.test import APIClient

from core import internal_auth
from core.tests.api_test_helpers import make_org
from integrations import services
from integrations.tests.conftest import FAKE_KEY, FAKE_TOKEN
from integrations.tests.helpers import connection_model

pytestmark = pytest.mark.django_db

TOKEN = "resolve-internal-token-0123456789"  # noqa: S105 - test fixture
CONFIG = {"store_url": "https://shop.example.com"}


class FakeNonceStore:
    def __init__(self):
        self.seen = set()

    def set(self, key, value, ex=None, nx=False):
        if nx and key in self.seen:
            return None
        self.seen.add(key)
        return True


@pytest.fixture(autouse=True)
def _internal_settings(monkeypatch):
    store = FakeNonceStore()
    monkeypatch.setattr(internal_auth, "nonce_client", lambda: store)
    with override_settings(AI_INTERNAL_TOKEN=TOKEN, KNOWLEDGE_INTERNAL_MAX_AGE_SECONDS=300):
        yield


def _path(org_public_id, integration_type=FAKE_KEY):
    return (
        f"/api/v1/integrations/internal/organisations/{org_public_id}/resolve/{integration_type}/"
    )


def _signed(path, *, method="GET", token=TOKEN, nonce=None, ts=None):
    ts = int(time.time()) if ts is None else ts
    nonce = nonce or uuid.uuid4().hex
    digest = hashlib.sha256(b"").hexdigest()
    canonical = f"{method}.{path}.{ts}.{nonce}.{digest}".encode()
    return {
        "HTTP_X_SHARPPACE_TIMESTAMP": str(ts),
        "HTTP_X_SHARPPACE_NONCE": nonce,
        "HTTP_X_SHARPPACE_SIGNATURE": hmac.new(
            token.encode(), canonical, hashlib.sha256
        ).hexdigest(),
    }


def _get(org_public_id, integration_type=FAKE_KEY, **signing):
    path = _path(org_public_id, integration_type)
    return APIClient().get(path, **_signed(path, **signing))


def _connect(org, status="connected"):
    connection = services.connect_integration(
        organisation=org,
        actor=None,
        actor_membership=None,
        integration_type=FAKE_KEY,
        name="Main",
        config=CONFIG,
        credentials={"api_token": FAKE_TOKEN},
    )
    connection_model().objects.filter(pk=connection.pk).update(status=status)
    connection.refresh_from_db()
    return connection


def test_connected_integration_is_available(fake_provider, store):
    org = make_org()
    connection = _connect(org)
    response = _get(org.public_id)
    assert response.status_code == 200
    assert response.json() == {
        "organisation_id": str(org.public_id),
        "integration_type": FAKE_KEY,
        "available": True,
        "status": "connected",
        "connection_id": str(connection.public_id),
        "config": CONFIG,
        "credential_version": 1,
    }


@pytest.mark.parametrize("status", ["pending", "error"])
def test_not_connected_integration_is_unavailable_but_reports_status(fake_provider, store, status):
    org = make_org()
    _connect(org, status=status)
    body = _get(org.public_id).json()
    assert body["available"] is False
    assert body["status"] == status
    assert "connection_id" not in body and "config" not in body


def test_disconnected_integration_looks_like_no_integration(fake_provider, store):
    org = make_org()
    connection = _connect(org)
    services.disconnect_integration(connection, actor=None, actor_membership=None)
    body = _get(org.public_id).json()
    assert body == {
        "organisation_id": str(org.public_id),
        "integration_type": FAKE_KEY,
        "available": False,
        "status": "none",
    }


def test_no_connection_and_unknown_organisation_have_the_same_shape(fake_provider, store):
    org = make_org()
    none = _get(org.public_id)
    unknown = _get(uuid.uuid4())
    assert none.status_code == unknown.status_code == 200
    assert (
        set(none.json())
        == set(unknown.json())
        == {
            "organisation_id",
            "integration_type",
            "available",
            "status",
        }
    )
    assert unknown.json()["available"] is False
    assert unknown.json()["status"] == "none"


def test_another_organisations_connection_is_never_returned(fake_provider, store):
    org_a, org_b = make_org(), make_org()
    _connect(org_a)
    body = _get(org_b.public_id).json()
    assert body["available"] is False
    assert "connection_id" not in body


def test_response_never_contains_credentials_or_the_reference(fake_provider, store):
    org = make_org()
    connection = _connect(org)
    text = _get(org.public_id).content.decode()
    assert FAKE_TOKEN not in text
    assert connection.credential_ref not in text
    assert "credential_ref" not in text


def test_unregistered_type_is_unavailable_not_an_error(store):
    org = make_org()
    response = _get(org.public_id, "no_such_platform")
    assert response.status_code == 200
    assert response.json()["available"] is False


@pytest.mark.parametrize("bad", ["Shop", "1shop", "a", "x" * 41])
def test_malformed_type_in_the_path_is_404(fake_provider, store, bad):
    org = make_org()
    path = _path(org.public_id, bad)
    assert APIClient().get(path, **_signed(path)).status_code == 404


# --- authentication ----------------------------------------------------------------


def test_unsigned_request_is_refused_before_any_lookup(fake_provider, store):
    org = make_org()
    _connect(org)
    assert APIClient().get(_path(org.public_id)).status_code == 403


def test_wrong_token_is_refused(fake_provider, store):
    org = make_org()
    other = "another-token-0123456789-abcdef"
    assert _get(org.public_id, token=other).status_code == 403


def test_stale_timestamp_is_refused(fake_provider, store):
    org = make_org()
    assert _get(org.public_id, ts=int(time.time()) - 10_000).status_code == 403


def test_replayed_request_is_refused(fake_provider, store):
    org = make_org()
    path = _path(org.public_id)
    headers = _signed(path, nonce="replay-1")
    client = APIClient()
    assert client.get(path, **headers).status_code == 200
    assert client.get(path, **headers).status_code == 403


def test_signature_for_one_organisation_cannot_be_used_for_another(fake_provider, store):
    org_a, org_b = make_org(), make_org()
    _connect(org_b)
    headers = _signed(_path(org_a.public_id))
    response = APIClient().get(_path(org_b.public_id), **headers)
    assert response.status_code == 403


def test_a_signed_in_browser_session_is_not_enough(fake_provider, store):
    from core.tests.api_test_helpers import acting_as, make_owner, signed_in_client

    org = make_org()
    owner = make_owner(org, "owner@example.com")
    client = acting_as(signed_in_client(owner.user), org)
    assert client.get(_path(org.public_id)).status_code == 403


@pytest.mark.parametrize("method", ["post", "put", "patch", "delete"])
def test_only_get_is_allowed(fake_provider, store, method):
    org = make_org()
    path = _path(org.public_id)
    response = getattr(APIClient(), method)(path, **_signed(path, method=method.upper()))
    assert response.status_code in (403, 405)


def test_lookup_query_count_is_bounded(fake_provider, store, django_assert_max_num_queries):
    org = make_org()
    _connect(org)
    with django_assert_max_num_queries(4):
        assert _get(org.public_id).status_code == 200
