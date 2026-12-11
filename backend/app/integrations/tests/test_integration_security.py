"""Task 8.11 - zero raw secrets in the database, logs, audit records and errors (RED)."""

import ast
import json
import logging
from pathlib import Path

import pytest
from django.apps import apps
from django.db import connection as db_connection

from integrations import services
from integrations.secret_store import InMemorySecretStore
from integrations.tests.conftest import FAKE_TOKEN
from integrations.tests.helpers import (
    connect,
    connection_url,
    make_org,
    owner_client,
)

APP_DIR = Path(__file__).resolve().parents[1]
ROTATED = "tok-ROTATED-SENSITIVE-4242"  # noqa: S105 - test fixture


def _dump_all_integration_and_audit_rows():
    chunks = []
    for label, model in (
        ("integrations", "IntegrationConnection"),
        ("audit", "DomainAuditEvent"),
        ("audit", "AuthorizationAuditEvent"),
    ):
        rows = apps.get_model(label, model).objects.values()
        chunks.append(json.dumps(list(rows), default=str))
    return "\n".join(chunks)


@pytest.mark.django_db
def test_full_lifecycle_leaves_no_secret_in_the_database_or_audit(fake_provider, store):
    client, _ = owner_client(make_org())
    created = connect(client).json()
    cid = created["connection_id"]
    client.post(connection_url(cid, "validate/"))
    client.post(
        connection_url(cid, "rotate-credentials/"),
        {"credentials": {"api_token": ROTATED}},
        format="json",
    )
    client.post(connection_url(cid, "validate/"))
    client.post(connection_url(cid, "disconnect/"))
    dump = _dump_all_integration_and_audit_rows()
    assert FAKE_TOKEN not in dump
    assert ROTATED not in dump


@pytest.mark.django_db
def test_credential_reference_never_reaches_audit_events(fake_provider, store):
    client, _ = owner_client(make_org())
    cid = connect(client).json()["connection_id"]
    ref = apps.get_model("integrations", "IntegrationConnection").objects.get().credential_ref
    client.post(connection_url(cid, "validate/"))
    events = apps.get_model("audit", "DomainAuditEvent").objects.values_list(
        "redacted_payload", flat=True
    )
    assert ref not in json.dumps(list(events))


@pytest.mark.django_db
def test_no_secret_in_logs_on_success_or_failure(fake_provider, store, caplog, monkeypatch):
    caplog.set_level(logging.DEBUG)
    client, _ = owner_client(make_org())
    cid = connect(client).json()["connection_id"]
    fake_provider.raise_unexpected = True  # exception text contains the token
    client.post(connection_url(cid, "validate/"))
    fake_provider.raise_unexpected = False
    fake_provider.outcome = "unreachable"
    client.post(connection_url(cid, "validate/"))
    client.post(
        connection_url(cid, "rotate-credentials/"),
        {"credentials": {"api_token": ROTATED}},
        format="json",
    )
    text = "\n".join(
        record.getMessage() + " " + json.dumps(record.__dict__, default=str)
        for record in caplog.records
    )
    assert FAKE_TOKEN not in text
    assert ROTATED not in text


@pytest.mark.django_db
def test_unexpected_provider_exception_is_not_logged_with_traceback_secrets(
    fake_provider, store, caplog
):
    caplog.set_level(logging.DEBUG)
    connection = services.connect_integration(
        organisation=make_org(),
        actor=None,
        actor_membership=None,
        integration_type="fake_store",
        name="Main",
        config={"store_url": "https://shop.example.com"},
        credentials={"api_token": FAKE_TOKEN},
    )
    fake_provider.raise_unexpected = True
    services.validate_connection(connection, actor=None, actor_membership=None)
    assert all(FAKE_TOKEN not in record.getMessage() for record in caplog.records)
    assert all(record.exc_info is None for record in caplog.records if "integration" in record.name)


@pytest.mark.django_db
def test_tenant_scoped_store_refuses_a_foreign_organisation_end_to_end(fake_provider, store):
    org_a, org_b = make_org(), make_org()
    client_a, _ = owner_client(org_a, "a@example.com")
    connect(client_a)
    ref = apps.get_model("integrations", "IntegrationConnection").objects.get().credential_ref
    from integrations.secret_store import SecretNotFoundError

    with pytest.raises(SecretNotFoundError):
        store.get(ref, organisation_id=str(org_b.public_id))


@pytest.mark.django_db
def test_database_column_names_hold_no_secret_material():
    with db_connection.cursor() as cursor:
        columns = {
            column.name
            for column in db_connection.introspection.get_table_description(
                cursor, "integrations_integrationconnection"
            )
        }
    assert {"password", "secret", "token", "api_key", "credentials"}.isdisjoint(columns)


@pytest.mark.unit
def test_in_memory_store_repr_does_not_expose_secrets():
    store = InMemorySecretStore(prefix="p")
    org, conn = "11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222"
    store.put(organisation_id=org, connection_id=conn, secret={"api_token": FAKE_TOKEN})
    assert FAKE_TOKEN not in repr(store)
    assert FAKE_TOKEN not in str(store)


@pytest.mark.unit
def test_integrations_app_does_not_import_other_domain_app_models():
    """Domain apps stay decoupled (test_app_structure rule). Tenant rows arrive as arguments."""
    forbidden = {"agents", "knowledge", "organisations", "permissions", "audit", "user", "accounts"}
    offenders = []
    for path in APP_DIR.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            elif isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            offenders += [
                f"{path.name}: {name}" for name in names if name.split(".")[0] in forbidden
            ]
    assert offenders == []


@pytest.mark.unit
def test_views_declare_explicit_permission_classes():
    source = (APP_DIR / "views.py").read_text(encoding="utf-8")
    assert "permission_classes" in source or "get_permissions" in source
    assert "AllowAny" not in source
