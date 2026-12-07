"""Task 2.04 — Logout and token revocation tests for `POST /api/v1/auth/logout/`.

Status: red. Written first, per CLAUDE.md section 4. The logout route and
service do not exist yet, so these tests fail until the owner incorporates the
2.04 code. Each failure is an assertion on the missing route (404) or the
missing import, not a fixture or environment error.

Behaviour these tests protect (decisions from the 2.04 proposal, K1 to K5):

- Logout returns `204` with no body (K1). It deletes the session row and clears
  the session cookie (K4).
- Logout ends only the current session. Other sessions of the same user stay
  valid (K2).
- Anonymous logout, repeated logout, a replayed cookie and a forged cookie all
  return `204`, the same as a real logout. The response never shows whether a
  session existed (K3).
- A session that has expired (idle or absolute) can still call logout. It gets
  `204`, and its row is removed.
- A logged-out cookie is refused, so a copied cookie cannot be replayed.
- Logout with an authenticated session needs a CSRF token, because
  SessionAuthentication enforces it (Task 2.01).
- Anonymous logout needs a CSRF token too (K5, needs owner approval).

Unit tests need no database. Tests marked `django_db` need the Compose
PostgreSQL service on the port set in .env.

Run from the repo root:  scripts/run-backend-tests.ps1 user/tests/test_logout.py
Or from backend/app/:    python -m pytest user/tests/test_logout.py
"""

from datetime import timedelta

import pytest
from django.conf import settings
from django.contrib.sessions.models import Session
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from user.tests.helpers import (
    LOGOUT_URL,
    authenticated_session,
    logged_in,
    probe,
    session_key,
)

# A session id that was never issued. Used to model a forged or stale cookie.
FORGED_KEY = "forged-session-key-that-was-never-issued"


def _logout(client):
    """POST a logout. Returns the response without asserting anything."""
    return client.post(LOGOUT_URL, format="json")


# --- Service (unit) -----------------------------------------------------------


@pytest.mark.unit
def test_logout_service_is_importable():
    # The logic lives in user/services.py, not in the view (CLAUDE.md 5a).
    from user.services import logout_user  # noqa: F401


# --- Valid logout -------------------------------------------------------------


@pytest.mark.django_db
def test_valid_logout_returns_204_with_empty_body(api, user):
    logged_in(api)

    res = _logout(api)

    assert res.status_code == status.HTTP_204_NO_CONTENT
    assert res.content == b""


@pytest.mark.django_db
def test_logout_deletes_the_session_row(api, user):
    logged_in(api)
    key = session_key(api)

    res = _logout(api)

    assert res.status_code == status.HTTP_204_NO_CONTENT
    assert not Session.objects.filter(session_key=key).exists()


@pytest.mark.django_db
def test_logout_clears_the_session_cookie(api, user):
    # An empty cookie value tells the browser to drop the session id.
    logged_in(api)

    res = _logout(api)

    assert res.status_code == status.HTTP_204_NO_CONTENT
    assert res.cookies["sessionid"].value == ""


@pytest.mark.security
@pytest.mark.django_db
def test_old_cookie_is_refused_after_logout(api, user):
    # The browser may keep a copy of the cookie. Replaying it after logout must fail.
    logged_in(api)
    old_key = session_key(api)
    assert _logout(api).status_code == status.HTTP_204_NO_CONTENT

    api.cookies["sessionid"] = old_key  # replay the cookie held before logout
    res = probe(api)

    assert res.status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.security
@pytest.mark.django_db
def test_logout_ends_only_the_current_session(user):
    # Decision K2: logout ends this session. A second device stays signed in.
    first = logged_in(APIClient())
    second = logged_in(APIClient())

    res = _logout(first)

    assert res.status_code == status.HTTP_204_NO_CONTENT
    assert probe(second).status_code == status.HTTP_200_OK


# --- Repeated and anonymous logout --------------------------------------------


@pytest.mark.django_db
def test_repeated_logout_returns_204(api, user):
    logged_in(api)
    assert _logout(api).status_code == status.HTTP_204_NO_CONTENT

    res = _logout(api)

    assert res.status_code == status.HTTP_204_NO_CONTENT


@pytest.mark.django_db
def test_anonymous_logout_returns_204(api):
    # No session at all. The response must not reveal that.
    res = _logout(api)

    assert res.status_code == status.HTTP_204_NO_CONTENT


@pytest.mark.security
@pytest.mark.django_db
def test_replayed_cookie_logout_returns_204(api, user):
    # The old cookie points to a deleted session. Logout must still answer 204.
    logged_in(api)
    old_key = session_key(api)
    assert _logout(api).status_code == status.HTTP_204_NO_CONTENT

    api.cookies["sessionid"] = old_key
    res = _logout(api)

    assert res.status_code == status.HTTP_204_NO_CONTENT


# --- Invalid token ------------------------------------------------------------


@pytest.mark.security
@pytest.mark.django_db
def test_forged_cookie_logout_returns_the_same_response_as_anonymous(api):
    # Decision K3: a forged cookie and no cookie give the same answer, so the
    # response reveals nothing about which session ids exist.
    anonymous = _logout(APIClient())
    api.cookies["sessionid"] = FORGED_KEY

    forged = _logout(api)

    assert anonymous.status_code == status.HTTP_204_NO_CONTENT
    assert forged.status_code == status.HTTP_204_NO_CONTENT
    assert forged.content == anonymous.content


@pytest.mark.security
@pytest.mark.django_db
def test_forged_cookie_logout_deletes_no_other_session(api, user):
    # Logout with a forged id must not touch a real session of another client.
    # The 204 check comes first, so a missing route cannot pass this test.
    other = logged_in(APIClient())
    other_key = session_key(other)
    api.cookies["sessionid"] = FORGED_KEY

    res = _logout(api)

    assert res.status_code == status.HTTP_204_NO_CONTENT
    assert Session.objects.filter(session_key=other_key).exists()


# --- Revoked token ------------------------------------------------------------


@pytest.mark.security
@pytest.mark.django_db
def test_login_after_logout_issues_a_new_session_key(api, user):
    # A revoked session id is never reused. The next login gets a fresh one.
    logged_in(api)
    old_key = session_key(api)
    assert _logout(api).status_code == status.HTTP_204_NO_CONTENT

    logged_in(api)

    assert session_key(api) != old_key


# --- Expired credentials ------------------------------------------------------


@pytest.mark.security
@pytest.mark.django_db
def test_logout_after_idle_expiry_returns_204_and_removes_the_row(api, user):
    # The idle window is backdated in the database. Logout still answers 204
    # and removes the expired row.
    logged_in(api)
    key = session_key(api)
    Session.objects.filter(session_key=key).update(
        expire_date=timezone.now() - timedelta(seconds=1)
    )

    res = _logout(api)

    assert res.status_code == status.HTTP_204_NO_CONTENT
    assert not Session.objects.filter(session_key=key).exists()


@pytest.mark.security
@pytest.mark.django_db
def test_logout_after_absolute_expiry_returns_204_and_removes_the_row(api, user):
    # The absolute lifetime has passed. The middleware ends the session before
    # the view runs. Logout still answers 204, and the row is gone.
    logged_in(api)
    key = session_key(api)
    session = api.session
    session["login_at"] = int(timezone.now().timestamp()) - (settings.SESSION_ABSOLUTE_AGE + 1)
    session.save()

    res = _logout(api)

    assert res.status_code == status.HTTP_204_NO_CONTENT
    assert not Session.objects.filter(session_key=key).exists()


# --- CSRF ---------------------------------------------------------------------


@pytest.mark.security
@pytest.mark.django_db
def test_authenticated_logout_without_csrf_token_is_refused_and_keeps_the_session(csrf_api, user):
    # SessionAuthentication enforces CSRF for a logged-in request. A forged
    # cross-site logout must fail, and the victim's session must survive.
    authenticated_session(csrf_api, user)
    key = session_key(csrf_api)

    res = _logout(csrf_api)

    assert res.status_code == status.HTTP_403_FORBIDDEN
    assert Session.objects.filter(session_key=key).exists()


@pytest.mark.security
@pytest.mark.django_db
def test_anonymous_logout_without_csrf_token_is_refused(csrf_api):
    # Decision K5 (needs owner approval): logout CSRF. A cross-site form that
    # logs the user out is a nuisance, so anonymous logout also needs the token,
    # as login and registration do (L6, D2). If K5 is not approved, delete this test.
    res = _logout(csrf_api)

    assert res.status_code == status.HTTP_403_FORBIDDEN


# --- Method -------------------------------------------------------------------


@pytest.mark.django_db
def test_get_is_not_allowed(api):
    # Logout is a state-changing POST. A GET must not log anyone out.
    res = api.get(LOGOUT_URL)

    assert res.status_code == status.HTTP_405_METHOD_NOT_ALLOWED
