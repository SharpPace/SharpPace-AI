"""Edge and race cases for Tasks 4.13, 8.11 and 5.10.

Added after the implementation (not RED-first) to cover failure branches: backend
errors, duplicate puts, concurrent disconnects, cleanup failures. Recorded as such in
docs/engineering/task-status.md.
"""

import json
import logging
import uuid

import pytest
from botocore.exceptions import EndpointConnectionError
from botocore.stub import Stubber
from django.db import IntegrityError

from core.exceptions import DomainConflictError, DomainValidationError
from integrations import secret_store, services
from integrations.models import IntegrationConnection
from integrations.secret_store import (
    AwsSecretsManagerStore,
    InMemorySecretStore,
    SecretNotFoundError,
    SecretStoreError,
)
from integrations.tests.conftest import FAKE_KEY, FAKE_TOKEN
from integrations.tests.helpers import make_org

PREFIX = "sharppace/test/integrations"
ORG = str(uuid.uuid4())
CONN = str(uuid.uuid4())
SECRET = {"api_token": FAKE_TOKEN}


def _connect(org):
    return services.connect_integration(
        organisation=org,
        actor=None,
        actor_membership=None,
        integration_type=FAKE_KEY,
        name="Main",
        config={"store_url": "https://shop.example.com"},
        credentials=SECRET,
    )


# --- in-memory store ---------------------------------------------------------------


@pytest.mark.unit
def test_memory_duplicate_put_is_a_store_error():
    store = InMemorySecretStore(prefix=PREFIX)
    store.put(organisation_id=ORG, connection_id=CONN, secret=SECRET)
    with pytest.raises(SecretStoreError):
        store.put(organisation_id=ORG, connection_id=CONN, secret=SECRET)


@pytest.mark.unit
def test_memory_get_and_rotate_of_an_unknown_valid_ref_are_not_found():
    store = InMemorySecretStore(prefix=PREFIX)
    ref = f"{PREFIX}/{ORG}/{CONN}"
    with pytest.raises(SecretNotFoundError):
        store.get(ref, organisation_id=ORG)
    with pytest.raises(SecretNotFoundError):
        store.rotate(ref, organisation_id=ORG, secret=SECRET)


@pytest.mark.unit
def test_non_string_ref_is_not_found():
    with pytest.raises(SecretNotFoundError):
        InMemorySecretStore(prefix=PREFIX).get(None, organisation_id=ORG)


# --- AWS store ---------------------------------------------------------------------


def _aws():
    import boto3

    client = boto3.client(
        "secretsmanager",
        region_name="eu-west-2",
        aws_access_key_id="testing",  # noqa: S106 - fake, Stubber blocks all network calls
        aws_secret_access_key="testing",  # noqa: S106
    )
    return AwsSecretsManagerStore(client, prefix=PREFIX), Stubber(client), client


@pytest.mark.unit
def test_aws_store_repr_shows_prefix_only():
    store, _, _ = _aws()
    assert repr(store) == f"AwsSecretsManagerStore(prefix={PREFIX!r})"


@pytest.mark.unit
def test_aws_transport_failure_is_a_generic_store_error(monkeypatch):
    store, _, client = _aws()

    def boom(**_kwargs):
        raise EndpointConnectionError(endpoint_url="https://internal.example")

    monkeypatch.setattr(client, "get_secret_value", boom)
    with pytest.raises(SecretStoreError) as caught:
        store.get(f"{PREFIX}/{ORG}/{CONN}", organisation_id=ORG)
    assert "internal.example" not in str(caught.value)


@pytest.mark.unit
def test_aws_get_with_invalid_json_is_a_store_error():
    store, stubber, _ = _aws()
    ref = f"{PREFIX}/{ORG}/{CONN}"
    with stubber:
        stubber.add_response(
            "get_secret_value",
            {"Name": "n", "VersionId": str(uuid.uuid4()), "SecretString": "{not json"},
            {"SecretId": ref},
        )
        with pytest.raises(SecretStoreError):
            store.get(ref, organisation_id=ORG)


@pytest.mark.unit
def test_factory_builds_the_aws_backend(settings, monkeypatch):
    import boto3

    settings.CREDENTIAL_STORE_BACKEND = "aws"
    settings.CREDENTIAL_STORE_PREFIX = PREFIX
    settings.CREDENTIAL_STORE_REGION = "eu-west-2"
    seen = {}

    def fake_client(service, region_name=None):
        seen.update(service=service, region=region_name)
        return object()

    monkeypatch.setattr(boto3, "client", fake_client)
    secret_store.get_secret_store.cache_clear()
    store = secret_store.get_secret_store()
    secret_store.get_secret_store.cache_clear()
    assert isinstance(store, AwsSecretsManagerStore)
    assert seen == {"service": "secretsmanager", "region": "eu-west-2"}


# --- services ----------------------------------------------------------------------


@pytest.mark.django_db
def test_cleanup_failure_after_a_failed_connect_is_logged_without_secrets(
    fake_provider, store, monkeypatch, caplog
):
    caplog.set_level(logging.ERROR)

    def audit_boom(**_kwargs):
        raise RuntimeError("audit down")

    def revoke_boom(*_a, **_k):
        raise SecretStoreError

    monkeypatch.setattr(services, "record_domain_event", audit_boom)
    monkeypatch.setattr(store, "revoke", revoke_boom)
    with pytest.raises(RuntimeError):
        _connect(make_org())
    assert any(r.getMessage() == "integration_secret_cleanup_failed" for r in caplog.records)
    assert all(FAKE_TOKEN not in r.getMessage() for r in caplog.records)


@pytest.mark.django_db
def test_concurrent_duplicate_connect_is_a_conflict(fake_provider, store, monkeypatch):
    """Two requests pass the exists() check; the partial unique constraint decides."""

    def clash(*_a, **_k):
        raise IntegrityError("duplicate key")

    monkeypatch.setattr(IntegrationConnection.objects, "create", clash)
    with pytest.raises(DomainConflictError):
        _connect(make_org())
    assert store.count() == 0


@pytest.mark.django_db
def test_disconnect_during_validation_wins(fake_provider, store, monkeypatch):
    connection = _connect(make_org())
    original = fake_provider.validate_connection

    def validate_then_disconnect(config, credentials):
        original(config, credentials)
        services.disconnect_integration(connection, actor=None, actor_membership=None)

    monkeypatch.setattr(fake_provider, "validate_connection", validate_then_disconnect)
    with pytest.raises(DomainValidationError):
        services.validate_connection(connection, actor=None, actor_membership=None)
    connection.refresh_from_db()
    assert connection.status == "disconnected"


@pytest.mark.django_db
def test_disconnect_during_rotation_wins(fake_provider, store, monkeypatch):
    connection = _connect(make_org())
    real_clean = services._clean

    def clean_then_disconnect(*args, **kwargs):
        cleaned = real_clean(*args, **kwargs)
        services.disconnect_integration(connection, actor=None, actor_membership=None)
        return cleaned

    monkeypatch.setattr(services, "_clean", clean_then_disconnect)
    with pytest.raises(DomainValidationError):
        services.rotate_credentials(
            connection, actor=None, actor_membership=None, credentials=SECRET
        )
    assert store.count() == 0


@pytest.mark.django_db
def test_rotation_rewrites_a_secret_removed_out_of_band(fake_provider, store):
    org = make_org()
    connection = _connect(org)
    store.revoke(connection.credential_ref, organisation_id=str(org.public_id))
    new = {"api_token": "tok-REWRITTEN-1"}
    rotated = services.rotate_credentials(
        connection, actor=None, actor_membership=None, credentials=new
    )
    assert rotated.credential_version == 2
    assert store.get(rotated.credential_ref, organisation_id=str(org.public_id)) == new


@pytest.mark.django_db
def test_disconnect_succeeds_when_the_backend_reports_the_secret_gone(
    fake_provider, store, monkeypatch
):
    connection = _connect(make_org())

    def gone(*_a, **_k):
        raise SecretNotFoundError

    monkeypatch.setattr(store, "revoke", gone)
    result = services.disconnect_integration(connection, actor=None, actor_membership=None)
    assert result.status == "disconnected"


@pytest.mark.django_db
def test_provider_error_is_logged_by_type_only(fake_provider, store, caplog):
    caplog.set_level(logging.WARNING)
    connection = _connect(make_org())
    fake_provider.raise_unexpected = True
    services.validate_connection(connection, actor=None, actor_membership=None)
    text = json.dumps([r.__dict__ for r in caplog.records], default=str)
    assert "RuntimeError" in text
    assert FAKE_TOKEN not in text
