"""Task 1.03 — Database foundation tests.

Covers PostgreSQL settings, connection handling, transaction and migration
conventions, the isolated test database, and `/health/db/`.

Unit cases need no database. Cases marked `django_db` need the Compose
PostgreSQL service (`docker compose up -d postgres`) on the port in .env.
Host-side runs: scripts/run-backend-tests.ps1 core/tests/test_database_foundation.py

Run from backend/app/:  python -m pytest core/tests/test_database_foundation.py
"""

from unittest import mock

import pytest
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.db import OperationalError, connection
from django.urls import resolve

from app_settings.settings.database import database_settings
from core.database import check_database

ENV = {
    "POSTGRES_HOST": "db.internal",
    "POSTGRES_PORT": "5432",
    "POSTGRES_DB": "sharppace",
    "POSTGRES_USER": "sharppace_app",
    "POSTGRES_PASSWORD": "not-a-real-value",  # noqa: S105 - test fixture
}


# --- Database settings (unit) ----------------------------------------------


@pytest.mark.unit
def test_database_settings_use_postgresql_engine():
    assert database_settings(ENV)["ENGINE"] == "django.db.backends.postgresql"


@pytest.mark.unit
def test_database_settings_read_postgres_environment_variables():
    cfg = database_settings(ENV)
    assert cfg["HOST"] == "db.internal"
    assert cfg["PORT"] == "5432"
    assert cfg["NAME"] == "sharppace"
    assert cfg["USER"] == "sharppace_app"
    assert cfg["PASSWORD"] == "not-a-real-value"  # noqa: S105 - test fixture


@pytest.mark.unit
def test_database_password_is_required():
    env = {k: v for k, v in ENV.items() if k != "POSTGRES_PASSWORD"}
    with pytest.raises(ImproperlyConfigured, match="POSTGRES_PASSWORD"):
        database_settings(env)


@pytest.mark.unit
def test_empty_database_password_is_rejected():
    with pytest.raises(ImproperlyConfigured, match="POSTGRES_PASSWORD"):
        database_settings({**ENV, "POSTGRES_PASSWORD": ""})


@pytest.mark.unit
def test_database_config_error_does_not_echo_other_values():
    env = {**ENV, "POSTGRES_PASSWORD": ""}
    with pytest.raises(ImproperlyConfigured) as excinfo:
        database_settings(env)
    message = str(excinfo.value)
    assert "sharppace_app" not in message
    assert "db.internal" not in message


@pytest.mark.unit
def test_connection_lifetime_is_bounded_and_health_checked():
    cfg = database_settings(ENV)
    assert 0 < cfg["CONN_MAX_AGE"] <= 600
    assert cfg["CONN_HEALTH_CHECKS"] is True


# --- Transaction and migration conventions (unit) ---------------------------


@pytest.mark.unit
def test_atomic_requests_is_declared_off_explicitly():
    default = settings.DATABASES["default"]
    assert "ATOMIC_REQUESTS" in default
    assert default["ATOMIC_REQUESTS"] is False


@pytest.mark.unit
def test_default_auto_field_is_bigautofield():
    assert settings.DEFAULT_AUTO_FIELD == "django.db.models.BigAutoField"


@pytest.mark.django_db
def test_no_pending_model_changes_without_migrations():
    # Phase 1 has no models. Any model change must come with a reviewed migration.
    call_command("makemigrations", "--check", "--dry-run", verbosity=0)


# --- Database connectivity (integration) -----------------------------------


@pytest.mark.integration
@pytest.mark.django_db
def test_test_run_uses_an_isolated_test_database():
    assert connection.vendor == "postgresql"
    assert connection.settings_dict["NAME"].startswith("test_")


@pytest.mark.integration
@pytest.mark.django_db
def test_check_database_returns_true_when_reachable():
    assert check_database() is True


@pytest.mark.integration
@pytest.mark.django_db
def test_check_database_returns_false_and_does_not_raise_on_failure():
    driver_message = "could not connect to host 10.0.0.5 as password=hunter2"
    with mock.patch.object(connection, "cursor", side_effect=OperationalError(driver_message)):
        assert check_database() is False


# --- Database health endpoint (integration and security) -------------------


@pytest.mark.integration
def test_db_health_route_resolves():
    assert resolve("/health/db/").url_name == "health-db"


@pytest.mark.integration
@pytest.mark.django_db
def test_db_health_returns_ok_when_database_is_reachable(client):
    response = client.get("/health/db/")
    assert response.status_code == 200
    assert "application/json" in response["Content-Type"]
    assert response.json() == {"status": "ok", "database": "ok"}


@pytest.mark.integration
@pytest.mark.django_db
def test_db_health_returns_503_without_leaking_details(client):
    driver_message = "could not connect to host 10.0.0.5 as password=hunter2"
    with mock.patch.object(connection, "cursor", side_effect=OperationalError(driver_message)):
        response = client.get("/health/db/")
    assert response.status_code == 503
    assert response.json() == {"status": "unavailable", "database": "unavailable"}
    body = response.content.decode()
    assert "10.0.0.5" not in body
    assert "hunter2" not in body
    assert "password" not in body.lower()
    assert "OperationalError" not in body


@pytest.mark.security
def test_db_health_is_read_only(client):
    assert client.post("/health/db/").status_code == 405


@pytest.mark.security
@pytest.mark.django_db
def test_db_health_is_public_and_needs_no_session(client):
    # Anonymous access is intentional: the probe reveals only ok/unavailable.
    assert client.get("/health/db/").status_code in {200, 503}
