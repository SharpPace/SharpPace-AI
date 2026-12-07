"""Task 2.05 amendment 1 (decisions E4, E5 and E6): delivery and settings tests.

Status: red. Written first, per CLAUDE.md section 4. Each failure is one of: the
missing `user/services.py` patch target, the missing `EMAIL_*` settings, or
production not failing fast. Nothing else.

Behaviour these tests protect:

- A reset email that fails to send for a KNOWN account still returns `202`, with
  the same body as an unknown account (E5). The failure is logged with the
  account's public id only. The reset link and token are never logged.
- Development mail goes to Mailpit over SMTP on `localhost:1025` (E4, Phase 0 7a).
- Production mail goes to the SendGrid SMTP relay on port 587 with TLS, username
  `apikey`, and the key read from `SENDGRID_API_KEY` (E4).
- Production fails at startup when `SENDGRID_API_KEY` is missing.

Settings modules are imported fresh with `sys.modules` cleared, so environment
changes made by a test take effect.

Run from the repo root:  scripts/run-backend-tests.ps1 user/tests/test_email_delivery.py
"""

import importlib
import logging
import sys
from unittest import mock

import pytest
from django.core.exceptions import ImproperlyConfigured
from rest_framework import status
from rest_framework.test import APIClient

from user.tests.helpers import EMAIL, RESET_REQUEST_URL

PROD_MODULE = "app_settings.settings.prod"
DEV_MODULE = "app_settings.settings.dev"


def _fresh_import(module_name):
    """Import a settings module again, so the current environment is read."""
    sys.modules.pop(module_name, None)
    return importlib.import_module(module_name)


# --- Delivery failure (E5) ----------------------------------------------------


@pytest.mark.security
@pytest.mark.django_db
def test_send_failure_for_known_account_still_returns_202(user):
    # A raised error here would return 500 for known accounts only, which reveals them.
    with mock.patch("user.services.send_password_reset_email", side_effect=OSError("smtp down")):
        res = APIClient().post(RESET_REQUEST_URL, {"email": EMAIL}, format="json")

    assert res.status_code == status.HTTP_202_ACCEPTED
    assert res.content == b""


@pytest.mark.security
@pytest.mark.django_db
def test_send_failure_is_logged_with_public_id_and_never_the_link(user, caplog):
    caplog.set_level(logging.ERROR)
    with mock.patch("user.services.send_password_reset_email", side_effect=OSError("smtp down")):
        APIClient().post(RESET_REQUEST_URL, {"email": EMAIL}, format="json")

    failures = [r for r in caplog.records if "Password reset email failed" in r.getMessage()]
    assert len(failures) == 1
    assert str(user.public_id) in failures[0].getMessage()
    assert "uid=" not in caplog.text
    assert "token=" not in caplog.text
    assert "reset-password" not in caplog.text


@pytest.mark.security
@pytest.mark.django_db
def test_send_failure_response_matches_unknown_account(user):
    # The response must not change when a send fails for a known account (E5).
    unknown = APIClient().post(RESET_REQUEST_URL, {"email": "nobody@example.com"}, format="json")
    with mock.patch("user.services.send_password_reset_email", side_effect=OSError("smtp down")):
        known = APIClient().post(RESET_REQUEST_URL, {"email": EMAIL}, format="json")

    assert known.status_code == unknown.status_code == status.HTTP_202_ACCEPTED
    assert known.content == unknown.content


# --- Development settings (E4, Phase 0 section 7a) ----------------------------


@pytest.mark.unit
def test_dev_mail_uses_smtp_to_mailpit_on_port_1025(monkeypatch):
    monkeypatch.delenv("EMAIL_HOST", raising=False)
    monkeypatch.delenv("EMAIL_PORT", raising=False)
    dev = _fresh_import(DEV_MODULE)

    assert dev.EMAIL_BACKEND == "django.core.mail.backends.smtp.EmailBackend"
    assert dev.EMAIL_HOST in {"localhost", "mailpit"}
    assert dev.EMAIL_PORT == 1025
    assert dev.EMAIL_USE_TLS is False


# --- Production settings (E4, SendGrid relay) ---------------------------------


@pytest.mark.unit
def test_prod_mail_uses_the_sendgrid_relay(monkeypatch):
    monkeypatch.setenv("SENDGRID_API_KEY", "test-only-not-a-real-key")
    prod = _fresh_import(PROD_MODULE)

    assert prod.EMAIL_BACKEND == "django.core.mail.backends.smtp.EmailBackend"
    assert prod.EMAIL_HOST == "smtp.sendgrid.net"
    assert prod.EMAIL_PORT == 587
    assert prod.EMAIL_USE_TLS is True
    assert prod.EMAIL_HOST_USER == "apikey"
    assert prod.EMAIL_HOST_PASSWORD == "test-only-not-a-real-key"  # noqa: S105 - test fixture


@pytest.mark.unit
def test_prod_fails_at_startup_when_the_sendgrid_key_is_missing(monkeypatch):
    monkeypatch.delenv("SENDGRID_API_KEY", raising=False)

    with pytest.raises(ImproperlyConfigured):
        _fresh_import(PROD_MODULE)
