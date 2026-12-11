"""Task 1.01 — Django project bootstrap tests.

Written before the implementation (roadmap Phase 1, TDD rule). Expected to fail
until the owner incorporates the approved configuration. See the Task 1.01 test
plan in the conversation for the case-to-behavior mapping.

Run from backend/app/:  pytest core/tests/test_project_bootstrap.py
"""

import importlib
import os
import subprocess
import sys
from pathlib import Path

import pytest
from django.conf import settings
from django.test import Client
from django.urls import resolve, reverse

BACKEND_DIR = Path(__file__).resolve().parents[2]

pytestmark = [pytest.mark.unit]


# --- Settings organisation -------------------------------------------------


@pytest.mark.parametrize(
    "module",
    [
        "app_settings.settings.base",
        "app_settings.settings.dev",
        "app_settings.settings.test",
        "app_settings.settings.prod",
    ],
)
def test_settings_split_modules_are_importable(module):
    assert importlib.import_module(module) is not None


def test_test_settings_are_explicit_and_safe():
    assert settings.DEBUG is False
    assert settings.PASSWORD_HASHERS[0] == "django.contrib.auth.hashers.MD5PasswordHasher"
    assert settings.EMAIL_BACKEND == "django.core.mail.backends.locmem.EmailBackend"


def test_base_settings_contain_no_hardcoded_secret_key():
    source = (BACKEND_DIR / "app_settings" / "settings" / "base.py").read_text(encoding="utf-8")
    assert "django-insecure" not in source
    assert 'SECRET_KEY = "' not in source and "SECRET_KEY = '" not in source


def test_env_str_raises_when_required_variable_is_missing(monkeypatch):
    from django.core.exceptions import ImproperlyConfigured

    base = importlib.import_module("app_settings.settings.base")
    monkeypatch.delenv("BOOTSTRAP_TEST_REQUIRED_VAR", raising=False)
    with pytest.raises(ImproperlyConfigured, match="BOOTSTRAP_TEST_REQUIRED_VAR"):
        base.env_str("BOOTSTRAP_TEST_REQUIRED_VAR")


def test_env_bool_returns_default_when_variable_is_unset(monkeypatch):
    base = importlib.import_module("app_settings.settings.base")
    monkeypatch.delenv("BOOTSTRAP_TEST_BOOL_VAR", raising=False)
    assert base.env_bool("BOOTSTRAP_TEST_BOOL_VAR", default=True) is True
    assert base.env_bool("BOOTSTRAP_TEST_BOOL_VAR") is False


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("true", True), (" YES ", True), ("1", True), ("on", True), ("false", False), ("0", False)],
)
def test_env_bool_parses_set_values(monkeypatch, raw, expected):
    base = importlib.import_module("app_settings.settings.base")
    monkeypatch.setenv("BOOTSTRAP_TEST_BOOL_VAR", raw)
    assert base.env_bool("BOOTSTRAP_TEST_BOOL_VAR", default=not expected) is expected


def test_swagger_routes_are_absent_when_disabled():
    from django.test import override_settings
    from django.urls import clear_url_caches

    # The schema and Swagger routes are owned by core/urls.py (url-structure proposal, U4).
    # The root urls.py only includes them, so the route list is read from core.urls.
    urls_module = importlib.import_module("core.urls")
    try:
        with override_settings(SWAGGER_ENABLED=False):
            clear_url_caches()
            importlib.reload(urls_module)
            names = {p.name for p in urls_module.urlpatterns}
            assert "swagger-ui" not in names
            assert "schema" in names
    finally:
        clear_url_caches()
        importlib.reload(urls_module)


def test_secret_key_is_required_outside_test_settings():
    env = {k: v for k, v in os.environ.items() if k != "DJANGO_SECRET_KEY"}
    env["DJANGO_SETTINGS_MODULE"] = "app_settings.settings.prod"
    env["DJANGO_DEBUG"] = "false"
    result = subprocess.run(
        [sys.executable, "-c", "import django; django.setup(); import django.conf"],
        cwd=BACKEND_DIR,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode != 0
    assert "DJANGO_SECRET_KEY" in result.stderr


def test_debug_is_never_enabled_by_prod_settings():
    prod = importlib.import_module("app_settings.settings.prod")
    assert prod.DEBUG is False


def test_allowed_hosts_come_from_environment_not_wildcard():
    prod = importlib.import_module("app_settings.settings.prod")
    assert "*" not in prod.ALLOWED_HOSTS


# --- Application registration ----------------------------------------------


@pytest.mark.parametrize(
    "app_label",
    [
        "django.contrib.auth",
        "django.contrib.contenttypes",
        "rest_framework",
        "drf_spectacular",
    ],
)
def test_required_apps_are_registered(app_label):
    assert app_label in settings.INSTALLED_APPS


def test_no_business_app_is_registered_in_phase_1():
    # Business modules are built in Phases 2–9 on a stable foundation.
    # `accounts` and `audit` are the approved Phase 2 apps (Task 2.09, STRUCT-1), so they are not listed here.
    # `organisations` is the approved Phase 3 app (Task 3.01), so it is not listed here either.
    # `permissions` is the approved Phase 3 app (Task 3.04), so it is not listed here either.
    # `agents` is the approved Phase 4 app (Task 4.01), so it is not listed here either.
    # `knowledge` is the approved Phase 7 app (Task 4.04, proposal section 4.1), so it is not listed here either.
    # `integrations` is the approved Phase 8 app (Task 4.13), so it is not listed here either.
    # `conversations` is the approved Phase 9 app (Task 4.10, OB-1), so it is not listed here either.
    # `support` is the approved Phase 9 app (Task 4.11, OB-1), so it is not listed here either.
    business = {
        "analytics",
    }
    registered = {app.split(".")[-1] for app in settings.INSTALLED_APPS}
    assert business.isdisjoint(registered)


# --- Security defaults -------------------------------------------------------


def test_default_permission_class_is_not_allow_any():
    from rest_framework.settings import api_settings

    permission_names = [p.__name__ for p in api_settings.DEFAULT_PERMISSION_CLASSES]
    assert "AllowAny" not in permission_names
    assert "IsAuthenticated" in permission_names


def test_default_authentication_classes_are_declared():
    from rest_framework.settings import api_settings

    assert api_settings.DEFAULT_AUTHENTICATION_CLASSES, (
        "authentication classes must be declared explicitly"
    )


def test_csrf_and_session_cookies_are_secure_in_prod():
    prod = importlib.import_module("app_settings.settings.prod")
    assert prod.SESSION_COOKIE_SECURE is True
    assert prod.CSRF_COOKIE_SECURE is True


# --- URL and entry points ----------------------------------------------------


def test_root_urlconf_is_config_urls():
    assert settings.ROOT_URLCONF == "app_settings.urls"


def test_wsgi_application_is_importable():
    module = importlib.import_module("app_settings.wsgi")
    assert hasattr(module, "application")


def test_asgi_application_is_importable():
    module = importlib.import_module("app_settings.asgi")
    assert hasattr(module, "application")


def test_health_endpoint_resolves():
    match = resolve("/health/")
    assert match.url_name == "health"


def test_health_endpoint_is_public_and_read_only(client: Client):
    response = client.get("/health/")
    assert response.status_code == 200
    assert "application/json" in response["Content-Type"]

    assert client.post("/health/").status_code == 405


def test_health_response_does_not_leak_configuration(client: Client):
    body = client.get("/health/").content.decode()
    assert settings.SECRET_KEY not in body
    assert "DJANGO_" not in body
    assert "POSTGRES" not in body


def test_api_schema_route_is_named():
    assert reverse("schema") == "/api/v1/schema/"


# --- Environment and database configuration --------------------------------


def test_database_engine_is_postgresql():
    default = settings.DATABASES["default"]
    assert default["ENGINE"] == "django.db.backends.postgresql"


# noinspection PyTypeChecker
def test_database_reads_postgres_environment_variables():
    # Task 1.03: Postgres env names live in database.py, not base.py.
    database = importlib.import_module("app_settings.settings.database")
    base = importlib.import_module("app_settings.settings.base")
    database_source = Path(database.__file__).read_text(encoding="utf-8")
    base_source = Path(base.__file__).read_text(encoding="utf-8")
    for name in (
        "POSTGRES_HOST",
        "POSTGRES_PORT",
        "POSTGRES_DB",
        "POSTGRES_USER",
        "POSTGRES_PASSWORD",
    ):
        assert name in database_source
        assert name not in base_source


def test_env_file_is_ignored_by_git():
    gitignore = (BACKEND_DIR.parent.parent / ".gitignore").read_text(encoding="utf-8")
    assert ".env" in {line.strip() for line in gitignore.splitlines()}


# --- Logging -----------------------------------------------------------------


def test_logging_is_configured_with_a_handler():
    assert settings.LOGGING, "LOGGING must be configured in base settings"
    assert settings.LOGGING.get("version") == 1
    assert settings.LOGGING.get("handlers")
    assert "console" in settings.LOGGING["handlers"]


def test_logging_does_not_disable_existing_loggers():
    assert settings.LOGGING.get("disable_existing_loggers") is False
