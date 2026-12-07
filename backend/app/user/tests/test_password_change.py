"""Task 2.05 — Password change tests for `POST /api/v1/auth/password/change/`.

Status: red. Written first, per CLAUDE.md section 4. The route and the service
do not exist yet, so these tests fail until the owner incorporates the 2.05
code. Each failure is an assertion on the missing route (404) or the missing
import, not a fixture or environment error.

Behaviour these tests protect (proposal decisions P1 to P3 for change):

- A logged-in user changes the password by sending the current password and
  the new one. Success returns `204` with no body.
- The new password works for login. The old one does not.
- The current session stays valid. Every other session of the same user is
  ended (Django's session auth hash, decision P1).
- A wrong current password returns `400` with `invalid_current_password`, and
  the password does not change.
- The new password goes through AUTH_PASSWORD_VALIDATORS (P2). Weak or
  email-like passwords return `400` with a `new_password` field error.
- Anonymous requests return `403` (R2). A logged-in request without a CSRF
  token returns `403`, and the password does not change (SessionAuthentication).
- Repeated wrong current passwords are throttled per user (P3): the sixth
  attempt within a minute returns `429`.

Unit tests need no database. Tests marked `django_db` need the Compose
PostgreSQL service on the port set in .env.

Run from the repo root:  scripts/run-backend-tests.ps1 user/tests/test_password_change.py
Or from backend/app/:    python -m pytest user/tests/test_password_change.py
"""

import pytest
from rest_framework import status
from rest_framework.test import APIClient

from user.tests.helpers import (
    EMAIL,
    NEW_PASSWORD,
    PASSWORD,
    PASSWORD_CHANGE_URL,
    authenticated_session,
    password_is,
    probe,
)

WRONG_CURRENT = "Not-The-Right-Password-7"  # noqa: S105 - test fixture


def _change(client, current=PASSWORD, new=NEW_PASSWORD):
    """POST a password change. Returns the response without asserting anything."""
    return client.post(
        PASSWORD_CHANGE_URL,
        {"current_password": current, "new_password": new},
        format="json",
    )


# --- Service (unit) -----------------------------------------------------------


@pytest.mark.unit
def test_change_password_service_is_importable():
    # The logic lives in user/services.py, not in the view (CLAUDE.md 5a).
    from user.services import change_password  # noqa: F401


# --- Valid change -------------------------------------------------------------


@pytest.mark.django_db
def test_valid_change_returns_204_with_empty_body(api, user):
    authenticated_session(api, user)

    res = _change(api)

    assert res.status_code == status.HTTP_204_NO_CONTENT
    assert res.content == b""


@pytest.mark.django_db
def test_new_password_logs_in_and_old_password_is_refused(api, user):
    authenticated_session(api, user)
    assert _change(api).status_code == status.HTTP_204_NO_CONTENT

    assert password_is(NEW_PASSWORD) is True
    assert password_is(PASSWORD) is False


@pytest.mark.django_db
def test_change_keeps_the_current_session(api, user):
    # Decision P1: update_session_auth_hash keeps this session valid.
    authenticated_session(api, user)
    assert _change(api).status_code == status.HTTP_204_NO_CONTENT

    assert probe(api).status_code == status.HTTP_200_OK


@pytest.mark.security
@pytest.mark.django_db
def test_change_invalidates_other_sessions(user):
    # A stolen session on another device must stop working after the change.
    current = authenticated_session(APIClient(), user)
    other = authenticated_session(APIClient(), user)
    assert probe(other).status_code == status.HTTP_200_OK

    assert _change(current).status_code == status.HTTP_204_NO_CONTENT

    assert probe(other).status_code == status.HTTP_403_FORBIDDEN


# --- Wrong current password ---------------------------------------------------


@pytest.mark.security
@pytest.mark.django_db
def test_wrong_current_password_returns_400_and_keeps_password(api, user):
    authenticated_session(api, user)

    res = _change(api, current=WRONG_CURRENT)

    assert res.status_code == status.HTTP_400_BAD_REQUEST
    assert res.data["code"] == "invalid_current_password"
    assert res.data["detail"] == "Current password is incorrect."
    assert password_is(PASSWORD) is True
    assert password_is(NEW_PASSWORD) is False


# --- New password validation (P2) ---------------------------------------------


@pytest.mark.django_db
@pytest.mark.parametrize(
    "weak_password",
    [
        "short1",  # below MinimumLengthValidator
        "123456789012",  # NumericPasswordValidator
        EMAIL,  # UserAttributeSimilarityValidator (same as the account email)
    ],
)
def test_weak_new_password_returns_400_with_field_error(api, user, weak_password):
    authenticated_session(api, user)

    res = _change(api, new=weak_password)

    assert res.status_code == status.HTTP_400_BAD_REQUEST
    assert "new_password" in res.data
    assert password_is(PASSWORD) is True


# --- Authentication and CSRF --------------------------------------------------


@pytest.mark.security
@pytest.mark.django_db
def test_anonymous_change_returns_403_and_keeps_password(api, user):
    # R2: unauthenticated requests get 403, not 401.
    res = _change(api)

    assert res.status_code == status.HTTP_403_FORBIDDEN
    assert password_is(PASSWORD) is True


@pytest.mark.security
@pytest.mark.django_db
def test_change_without_csrf_token_is_refused_and_keeps_password(csrf_api, user):
    # SessionAuthentication enforces CSRF for a logged-in request. A forged
    # cross-site form must not change the password.
    authenticated_session(csrf_api, user)

    res = _change(csrf_api)

    assert res.status_code == status.HTTP_403_FORBIDDEN
    assert password_is(PASSWORD) is True


# --- Input validation ---------------------------------------------------------


@pytest.mark.django_db
def test_missing_fields_return_400(api, user):
    authenticated_session(api, user)

    res = api.post(PASSWORD_CHANGE_URL, {}, format="json")

    assert res.status_code == status.HTTP_400_BAD_REQUEST


# --- Throttle (P3) ------------------------------------------------------------


@pytest.mark.security
@pytest.mark.django_db
def test_repeated_wrong_current_password_is_throttled(api, user):
    # Five wrong attempts in a minute are allowed. The sixth returns 429.
    authenticated_session(api, user)
    for _ in range(5):
        assert _change(api, current=WRONG_CURRENT).status_code == status.HTTP_400_BAD_REQUEST

    res = _change(api, current=WRONG_CURRENT)

    assert res.status_code == status.HTTP_429_TOO_MANY_REQUESTS


# --- Method -------------------------------------------------------------------


@pytest.mark.django_db
def test_get_is_not_allowed(api, user):
    authenticated_session(api, user)

    res = api.get(PASSWORD_CHANGE_URL)

    assert res.status_code == status.HTTP_405_METHOD_NOT_ALLOWED
