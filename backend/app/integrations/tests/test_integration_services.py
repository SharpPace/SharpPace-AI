"""Task 4.13 / 8.11 - integration services: connect, validate, rotate, disconnect (RED)."""

import json

import pytest
from django.apps import apps

from core.exceptions import (
    DomainConflictError,
    DomainNotFoundError,
    DomainServiceUnavailableError,
    DomainValidationError,
)
from integrations import services
from integrations.models import IntegrationConnection
from integrations.secret_store import SecretNotFoundError, SecretStoreError
from integrations.tests.conftest import FAKE_KEY, FAKE_TOKEN
from integrations.tests.helpers import make_org

pytestmark = pytest.mark.django_db

CONFIG = {"store_url": "https://shop.example.com"}
CREDENTIALS = {"api_token": FAKE_TOKEN}


def _connect(org, **over):
    values = {
        "organisation": org,
        "actor": None,
        "actor_membership": None,
        "integration_type": FAKE_KEY,
        "name": "Main store",
        "config": CONFIG,
        "credentials": CREDENTIALS,
    }
    values.update(over)
    return services.connect_integration(**values)


def _events(event_type=None):
    queryset = apps.get_model("audit", "DomainAuditEvent").objects.all()
    return queryset.filter(event_type=event_type) if event_type else queryset


# --- connect -----------------------------------------------------------------------


def test_connect_creates_a_pending_connection_with_an_opaque_reference(fake_provider, store):
    org = make_org()
    connection = _connect(org)
    assert connection.status == "pending"
    assert connection.organisation_id == org.pk
    assert connection.credential_version == 1
    assert connection.credential_ref.endswith(f"/{org.public_id}/{connection.public_id}")
    assert FAKE_TOKEN not in connection.credential_ref
    assert connection.config == CONFIG


def test_connect_stores_the_secret_only_in_the_secret_store(fake_provider, store):
    org = make_org()
    connection = _connect(org)
    assert store.get(connection.credential_ref, organisation_id=str(org.public_id)) == CREDENTIALS
    row = IntegrationConnection.objects.values().get(pk=connection.pk)
    assert FAKE_TOKEN not in json.dumps(row, default=str)


def test_connect_does_not_call_the_provider(fake_provider, store):
    _connect(make_org())
    assert fake_provider.calls == []


def test_connect_unknown_type_is_a_validation_error(fake_provider, store):
    with pytest.raises(DomainValidationError):
        _connect(make_org(), integration_type="no_such_platform")


@pytest.mark.parametrize(
    "config",
    [{}, {"store_url": "not-a-url"}, {"store_url": "https://x.example", "extra": 1}],
)
def test_connect_invalid_config_is_a_validation_error_and_stores_nothing(
    fake_provider, store, config
):
    with pytest.raises(DomainValidationError):
        _connect(make_org(), config=config)
    assert IntegrationConnection.objects.count() == 0
    assert store.count() == 0


@pytest.mark.parametrize("credentials", [{}, {"api_token": ""}, {"api_token": "t", "x": "y"}])
def test_connect_invalid_credentials_is_a_validation_error_and_stores_nothing(
    fake_provider, store, credentials
):
    with pytest.raises(DomainValidationError):
        _connect(make_org(), credentials=credentials)
    assert IntegrationConnection.objects.count() == 0
    assert store.count() == 0


def test_validation_error_message_never_echoes_credentials(fake_provider, store):
    with pytest.raises(DomainValidationError) as caught:
        _connect(make_org(), credentials={"api_token": FAKE_TOKEN, "surprise": FAKE_TOKEN})
    assert FAKE_TOKEN not in str(caught.value)


def test_second_live_connection_of_a_type_is_a_conflict_and_stores_nothing(fake_provider, store):
    org = make_org()
    _connect(org)
    with pytest.raises(DomainConflictError):
        _connect(org, name="Another")
    assert store.count() == 1


def test_connect_succeeds_again_after_disconnect(fake_provider, store):
    org = make_org()
    first = _connect(org)
    services.disconnect_integration(first, actor=None, actor_membership=None)
    assert _connect(org, name="Replacement").status == "pending"


def test_secret_store_failure_aborts_connect_cleanly(fake_provider, store, monkeypatch):
    def boom(**_kwargs):
        raise SecretStoreError("store down")

    monkeypatch.setattr(store, "put", boom)
    with pytest.raises(DomainServiceUnavailableError):
        _connect(make_org())
    assert IntegrationConnection.objects.count() == 0


def test_failure_after_storing_the_secret_revokes_it(fake_provider, store, monkeypatch):
    """No orphaned secret if the audit write (inside the transaction) fails."""

    def boom(**_kwargs):
        raise RuntimeError("audit down")

    monkeypatch.setattr(services, "record_domain_event", boom)
    with pytest.raises(RuntimeError):
        _connect(make_org())
    assert IntegrationConnection.objects.count() == 0
    assert store.count() == 0


def test_connect_audit_event_has_safe_payload_only(fake_provider, store):
    connection = _connect(make_org())
    (event,) = _events("integration.connected")
    assert event.entity_type == "integration_connection"
    assert event.entity_ref == str(connection.public_id)
    assert event.redacted_payload == {
        "integration_type": FAKE_KEY,
        "status": "pending",
        "credential_version": 1,
    }
    assert FAKE_TOKEN not in json.dumps(event.redacted_payload)
    assert connection.credential_ref not in json.dumps(event.redacted_payload)


# --- validate ----------------------------------------------------------------------


def test_validate_success_marks_connected(fake_provider, store):
    org = make_org()
    connection = _connect(org)
    result = services.validate_connection(connection, actor=None, actor_membership=None)
    assert result.status == "connected"
    assert result.last_validated_at is not None
    assert result.last_error_code == ""
    assert result.last_error_at is None
    (config, credentials) = fake_provider.calls[0]
    assert config == CONFIG
    assert credentials == CREDENTIALS


@pytest.mark.parametrize(
    "code", ["invalid_credentials", "unreachable", "rate_limited", "unexpected_response"]
)
def test_validate_provider_failure_sets_error_state_with_code_only(fake_provider, store, code):
    connection = _connect(make_org())
    fake_provider.outcome = code
    result = services.validate_connection(connection, actor=None, actor_membership=None)
    assert result.status == "error"
    assert result.last_error_code == code
    assert result.last_error_at is not None
    assert result.last_validated_at is None


def test_validate_unexpected_exception_is_a_generic_error_never_the_message(fake_provider, store):
    connection = _connect(make_org())
    fake_provider.raise_unexpected = True
    result = services.validate_connection(connection, actor=None, actor_membership=None)
    assert result.status == "error"
    assert result.last_error_code == "unexpected_response"
    row = json.dumps(IntegrationConnection.objects.values().get(pk=connection.pk), default=str)
    assert FAKE_TOKEN not in row


def test_validate_recovers_from_error(fake_provider, store):
    connection = _connect(make_org())
    fake_provider.outcome = "unreachable"
    services.validate_connection(connection, actor=None, actor_membership=None)
    fake_provider.outcome = None
    result = services.validate_connection(connection, actor=None, actor_membership=None)
    assert result.status == "connected"
    assert result.last_error_code == ""
    assert result.last_error_at is None


def test_validate_with_missing_secret_is_an_error_state(fake_provider, store):
    org = make_org()
    connection = _connect(org)
    store.revoke(connection.credential_ref, organisation_id=str(org.public_id))
    result = services.validate_connection(connection, actor=None, actor_membership=None)
    assert result.status == "error"
    assert result.last_error_code == "credentials_unavailable"
    assert fake_provider.calls == []


def test_validate_secret_store_outage_is_503_not_an_error_state(fake_provider, store, monkeypatch):
    connection = _connect(make_org())

    def boom(*_a, **_k):
        raise SecretStoreError("down")

    monkeypatch.setattr(store, "get", boom)
    with pytest.raises(DomainServiceUnavailableError):
        services.validate_connection(connection, actor=None, actor_membership=None)
    connection.refresh_from_db()
    assert connection.status == "pending"


def test_validate_unregistered_provider_is_a_validation_error(fake_provider, store):
    connection = _connect(make_org())
    IntegrationConnection.objects.filter(pk=connection.pk).update(integration_type="gone")
    connection.refresh_from_db()
    with pytest.raises(DomainValidationError):
        services.validate_connection(connection, actor=None, actor_membership=None)


def test_validate_disconnected_connection_is_refused(fake_provider, store):
    connection = _connect(make_org())
    services.disconnect_integration(connection, actor=None, actor_membership=None)
    with pytest.raises(DomainValidationError):
        services.validate_connection(connection, actor=None, actor_membership=None)


def test_validate_audit_events(fake_provider, store):
    connection = _connect(make_org())
    services.validate_connection(connection, actor=None, actor_membership=None)
    fake_provider.outcome = "unreachable"
    services.validate_connection(connection, actor=None, actor_membership=None)
    ok, failed = _events("integration.validated"), _events("integration.validation_failed")
    assert ok.count() == 1
    (event,) = failed
    assert event.redacted_payload["error_code"] == "unreachable"
    assert FAKE_TOKEN not in json.dumps(event.redacted_payload)


# --- rotate ------------------------------------------------------------------------


def test_rotate_replaces_the_secret_and_requires_revalidation(fake_provider, store):
    org = make_org()
    connection = services.validate_connection(_connect(org), actor=None, actor_membership=None)
    new = {"api_token": "tok-NEW-ROTATED-999"}
    rotated = services.rotate_credentials(
        connection, actor=None, actor_membership=None, credentials=new
    )
    assert rotated.credential_version == 2
    assert rotated.status == "pending"
    assert rotated.credential_ref == connection.credential_ref
    assert store.get(rotated.credential_ref, organisation_id=str(org.public_id)) == new
    assert rotated.last_validated_at is None


def test_rotate_invalid_credentials_keeps_the_old_secret(fake_provider, store):
    org = make_org()
    connection = _connect(org)
    with pytest.raises(DomainValidationError):
        services.rotate_credentials(
            connection, actor=None, actor_membership=None, credentials={"api_token": ""}
        )
    connection.refresh_from_db()
    assert connection.credential_version == 1
    assert store.get(connection.credential_ref, organisation_id=str(org.public_id)) == CREDENTIALS


def test_rotate_store_failure_keeps_version_and_raises_503(fake_provider, store, monkeypatch):
    connection = _connect(make_org())

    def boom(*_a, **_k):
        raise SecretStoreError("down")

    monkeypatch.setattr(store, "rotate", boom)
    with pytest.raises(DomainServiceUnavailableError):
        services.rotate_credentials(
            connection, actor=None, actor_membership=None, credentials=CREDENTIALS
        )
    connection.refresh_from_db()
    assert connection.credential_version == 1


def test_rotate_disconnected_connection_is_refused(fake_provider, store):
    connection = _connect(make_org())
    services.disconnect_integration(connection, actor=None, actor_membership=None)
    with pytest.raises(DomainValidationError):
        services.rotate_credentials(
            connection, actor=None, actor_membership=None, credentials=CREDENTIALS
        )


def test_rotate_audit_event_records_version_only(fake_provider, store):
    connection = _connect(make_org())
    services.rotate_credentials(
        connection, actor=None, actor_membership=None, credentials={"api_token": "tok-N-1"}
    )
    (event,) = _events("integration.credentials_rotated")
    assert event.redacted_payload["credential_version"] == 2
    assert "tok-N-1" not in json.dumps(event.redacted_payload)


# --- disconnect --------------------------------------------------------------------


def test_disconnect_revokes_the_secret_and_clears_the_reference(fake_provider, store):
    org = make_org()
    connection = _connect(org)
    ref = connection.credential_ref
    result = services.disconnect_integration(connection, actor=None, actor_membership=None)
    assert result.status == "disconnected"
    assert result.credential_ref == ""
    with pytest.raises(SecretNotFoundError):
        store.get(ref, organisation_id=str(org.public_id))


def test_disconnect_clears_error_state(fake_provider, store):
    connection = _connect(make_org())
    fake_provider.outcome = "unreachable"
    services.validate_connection(connection, actor=None, actor_membership=None)
    result = services.disconnect_integration(connection, actor=None, actor_membership=None)
    assert result.last_error_code == ""


def test_disconnect_twice_is_a_validation_error(fake_provider, store):
    connection = _connect(make_org())
    services.disconnect_integration(connection, actor=None, actor_membership=None)
    with pytest.raises(DomainValidationError):
        services.disconnect_integration(connection, actor=None, actor_membership=None)


def test_disconnect_store_failure_leaves_the_connection_connected(
    fake_provider, store, monkeypatch
):
    """A secret that was not revoked must not be reported as disconnected."""
    connection = services.validate_connection(
        _connect(make_org()), actor=None, actor_membership=None
    )

    def boom(*_a, **_k):
        raise SecretStoreError("down")

    monkeypatch.setattr(store, "revoke", boom)
    with pytest.raises(DomainServiceUnavailableError):
        services.disconnect_integration(connection, actor=None, actor_membership=None)
    connection.refresh_from_db()
    assert connection.status == "connected"
    assert connection.credential_ref != ""


def test_disconnect_audit_event(fake_provider, store):
    connection = _connect(make_org())
    services.disconnect_integration(connection, actor=None, actor_membership=None)
    (event,) = _events("integration.disconnected")
    assert event.redacted_payload["status"] == "disconnected"


# --- lookup ------------------------------------------------------------------------


def test_get_connection_is_tenant_scoped(fake_provider, store):
    org_a, org_b = make_org(), make_org()
    connection = _connect(org_a)
    assert services.get_connection(org_a, connection.public_id) == connection
    with pytest.raises(DomainNotFoundError):
        services.get_connection(org_b, connection.public_id)


def test_service_unavailable_error_maps_to_503():
    assert DomainServiceUnavailableError.status_code == 503
    assert DomainServiceUnavailableError.code == "service_unavailable"
