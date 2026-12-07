"""Task 2.03 — Login tests for `POST /api/auth/login/`.

Status: passing. Written first (red), per CLAUDE.md section 4, then made green by
the approved 2.03 code (decisions L1 to L7, approved 2026-12-07). Keep these tests
as the regression guard for login, sessions and throttling.

Behaviour these tests protect (proposal decisions L1 to L7 in brackets):

- A valid email and password start a session. The response is `200` with
  `email` and `public_id`. The session cookie is `HttpOnly`, `SameSite=Lax`, and
  `Secure` in production.
- Login cycles the session key, so an attacker-chosen session id cannot be kept
  after login (session fixation).
- The login time is stored in the session as `login_at` (L5). The absolute
  lifetime depends on it.
- A wrong password, an unknown email, and an inactive account all return the
  same `400` body (L1, L2). An attacker cannot tell which one occurred.
- A failed login starts no session.
- A POST without a CSRF token is refused (L6).
- A session is refused after the idle window (`SESSION_COOKIE_AGE`). Activity
  renews the window.
- A session is refused after the absolute lifetime (`SESSION_ABSOLUTE_AGE`),
  even when it is still active. The session is then flushed, so the old cookie
  never works again (L7).
- The sixth attempt within a minute returns `429` with `Retry-After`. Successful
  attempts count too (L4).

Unit tests need no database. Tests marked `django_db` need the Compose
PostgreSQL service on the port set in .env.

Run from the repo root:  scripts/run-backend-tests.ps1 user/tests/test_login.py
Or from backend/app/:    python -m pytest user/tests/test_login.py
"""

from datetime import timedelta

import pytest
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.sessions.models import Session
from django.core.cache import cache
from django.test import override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

LOGIN_URL = "/api/auth/login/"
# Protected test endpoint from urls_probe.py. It exists only in tests.
PROBE_URL = "/test-probe/whoami/"
PROBE_URLCONF = "user.tests.urls_probe"
PASSWORD = "Correct-Horse-9-battery"  # noqa: S105 - test fixture
WRONG_PASSWORD = "Wrong-Horse-9-battery"  # noqa: S105 - test fixture
EMAIL = "alice@example.com"
# The single failure body for wrong password, unknown email and inactive account (L1, L2).
GENERIC_FAILURE = {"detail": "Invalid email or password.", "code": "invalid_credentials"}


@pytest.fixture(autouse=True)
def _clear_throttle_cache():
    """Clear the login counter before and after each test.

    The throttle counts in Django's cache. The cache is shared across tests, so
    without this a later test would see the attempts of an earlier one.
    """
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def api():
    """Plain client. Anonymous requests skip CSRF checks, as in production DRF."""
    return APIClient()


@pytest.fixture
def csrf_api():
    """Client that enforces CSRF checks, as a browser would send requests."""
    return APIClient(enforce_csrf_checks=True)


@pytest.fixture
def user(db):
    """A known active account to log in with."""
    return get_user_model().objects.create_user(email=EMAIL, password=PASSWORD)


def _login(client, email=EMAIL, password=PASSWORD):
    """POST a login attempt. Returns the response without asserting anything."""
    return client.post(LOGIN_URL, {"email": email, "password": password}, format="json")


def _logged_in(client):
    """Log in and assert success first.

    Tests that go on to check sessions call this. If the login itself fails,
    the test reports that failure, not a confusing `KeyError` later.
    """
    res = _login(client)
    assert res.status_code == status.HTTP_200_OK, res.content
    return client


def _session_key(client):
    """The session id from the client's `sessionid` cookie."""
    return client.cookies["sessionid"].value


# --- Settings (unit) ----------------------------------------------------------


@pytest.mark.unit
def test_login_rate_is_configured_at_five_per_minute():
    # The throttle reads this setting. If it is missing, the rate limit silently does not apply.
    assert settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]["login"] == "5/min"


@pytest.mark.unit
def test_production_session_cookie_is_secure():
    # Production must send the session cookie only over HTTPS. Checked from the settings file.
    from app_settings.settings import prod

    assert prod.SESSION_COOKIE_SECURE is True


# --- Valid credentials --------------------------------------------------------


@pytest.mark.django_db
def test_valid_credentials_return_200_with_email_and_public_id(api, user):
    res = _login(api)

    assert res.status_code == status.HTTP_200_OK
    assert res.data["email"] == EMAIL
    assert "public_id" in res.data
    assert "password" not in res.data


@pytest.mark.django_db
def test_login_sets_httponly_samesite_session_cookie(api, user):
    # HttpOnly stops page scripts from reading the session cookie.
    # SameSite=Lax stops most cross-site requests from sending it.
    res = _login(api)

    assert res.status_code == status.HTTP_200_OK
    cookie = res.cookies["sessionid"]
    assert cookie["httponly"] is True
    assert cookie["samesite"] == "Lax"


@pytest.mark.django_db
def test_login_email_is_case_and_whitespace_insensitive(api, user):
    # Same normalisation as registration (Task 2.02). Otherwise a user who
    # registered as "Alice@..." could not log in.
    res = _login(api, email="  ALICE@Example.com ")

    assert res.status_code == status.HTTP_200_OK


@pytest.mark.django_db
def test_login_cycles_the_session_key(api, user):
    # Session fixation: an attacker plants a known session id, the victim logs
    # in with it, and the attacker reuses it. Cycling the key after login
    # defeats this, because the planted id no longer maps to a session.
    _ = api.session  # creates an anonymous session and sets its cookie
    before = _session_key(api)

    res = _login(api)

    assert res.status_code == status.HTTP_200_OK
    assert _session_key(api) != before


@pytest.mark.django_db
def test_login_records_login_time_in_session(api, user):
    # The absolute lifetime is measured from this value, not from the last activity.
    _logged_in(api)

    login_at = api.session["login_at"]
    assert isinstance(login_at, int)
    assert abs(timezone.now().timestamp() - login_at) < 60


@pytest.mark.django_db
def test_authenticated_session_can_use_a_protected_endpoint(api, user):
    # The login must produce a session the rest of the API accepts.
    _logged_in(api)

    with override_settings(ROOT_URLCONF=PROBE_URLCONF):
        res = api.get(PROBE_URL)

    assert res.status_code == status.HTTP_200_OK
    assert res.data["email"] == EMAIL


# --- Invalid credentials and account state ------------------------------------


@pytest.mark.django_db
def test_wrong_password_returns_generic_400(api, user):
    res = _login(api, password=WRONG_PASSWORD)

    assert res.status_code == status.HTTP_400_BAD_REQUEST
    assert res.data == GENERIC_FAILURE


@pytest.mark.django_db
def test_unknown_email_returns_the_same_body_as_wrong_password(api, user):
    # Enumeration: if "unknown email" and "wrong password" differ, an attacker
    # can learn which emails have accounts. Decision L2.
    wrong_password = _login(api, password=WRONG_PASSWORD)
    unknown_email = _login(api, email="nobody@example.com")

    assert unknown_email.status_code == status.HTTP_400_BAD_REQUEST
    assert unknown_email.data == wrong_password.data


@pytest.mark.django_db
def test_inactive_account_returns_the_same_body_as_wrong_password(api, user):
    # An inactive account is refused by ModelBackend. The response matches a wrong
    # password, so the attacker learns nothing about the account's state.
    user.is_active = False
    user.save()

    res = _login(api)

    assert res.status_code == status.HTTP_400_BAD_REQUEST
    assert res.data == GENERIC_FAILURE
    assert "sessionid" not in res.cookies


@pytest.mark.django_db
def test_failed_login_does_not_start_a_session(api, user):
    # Checks the status first. Without it, a 404 (no route) would also pass,
    # because a 404 sets no cookie.
    res = _login(api, password=WRONG_PASSWORD)

    assert res.status_code == status.HTTP_400_BAD_REQUEST
    assert "sessionid" not in res.cookies


@pytest.mark.django_db
@pytest.mark.parametrize(
    "payload",
    [
        {"password": PASSWORD},  # email missing
        {"email": EMAIL},  # password missing
        {"email": "", "password": PASSWORD},  # blank email
        {"email": EMAIL, "password": ""},  # blank password
        {"email": None, "password": None},  # nulls
    ],
)
def test_missing_or_blank_fields_return_400(api, user, payload):
    res = api.post(LOGIN_URL, payload, format="json")

    assert res.status_code == status.HTTP_400_BAD_REQUEST


@pytest.mark.django_db
def test_non_object_body_returns_400(api):
    # A JSON list is valid JSON but not a login payload.
    res = api.post(LOGIN_URL, ["not", "an", "object"], format="json")

    assert res.status_code == status.HTTP_400_BAD_REQUEST


@pytest.mark.django_db
def test_get_is_not_allowed(api):
    # Login is a POST-only action. A GET must not reveal anything about the endpoint.
    res = api.get(LOGIN_URL)

    assert res.status_code == status.HTTP_405_METHOD_NOT_ALLOWED


# --- CSRF ---------------------------------------------------------------------


@pytest.mark.security
@pytest.mark.django_db
def test_login_without_csrf_token_is_refused(csrf_api, user):
    # Login CSRF: a malicious page submits a login form in the victim's browser,
    # which signs the victim in as the attacker's account. A CSRF token stops
    # this (decision L6). The attacker's session cookie is never set.
    res = _login(csrf_api)

    assert res.status_code == status.HTTP_403_FORBIDDEN
    assert "sessionid" not in res.cookies


# --- Protected endpoint without a session -------------------------------------


@pytest.mark.django_db
def test_protected_endpoint_without_session_returns_403(api):
    # Baseline: anonymous access is refused. This already passes, because
    # SessionAuthentication and IsAuthenticated are in place.
    with override_settings(ROOT_URLCONF=PROBE_URLCONF):
        res = api.get(PROBE_URL)

    assert res.status_code == status.HTTP_403_FORBIDDEN


# --- Idle timeout -------------------------------------------------------------


@pytest.mark.security
@pytest.mark.django_db
def test_session_expiry_is_set_to_the_idle_window(api, user):
    # The stored expiry must match SESSION_COOKIE_AGE, within one minute.
    _logged_in(api)

    expire_date = Session.objects.get(session_key=_session_key(api)).expire_date
    expected = timezone.now() + timedelta(seconds=settings.SESSION_COOKIE_AGE)
    assert abs((expire_date - expected).total_seconds()) < 60


@pytest.mark.security
@pytest.mark.django_db
def test_idle_session_past_expiry_is_logged_out(api, user):
    # The expiry is backdated in the database rather than waiting 30 minutes.
    _logged_in(api)
    Session.objects.filter(session_key=_session_key(api)).update(
        expire_date=timezone.now() - timedelta(seconds=1)
    )

    with override_settings(ROOT_URLCONF=PROBE_URLCONF):
        res = api.get(PROBE_URL)

    assert res.status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.security
@pytest.mark.django_db
def test_activity_renews_the_idle_window(api, user):
    # Set the expiry to 5 minutes away. One request should push it back to about 30.
    # This is the sliding window: active users stay signed in.
    _logged_in(api)
    key = _session_key(api)
    Session.objects.filter(session_key=key).update(
        expire_date=timezone.now() + timedelta(minutes=5)
    )

    with override_settings(ROOT_URLCONF=PROBE_URLCONF):
        res = api.get(PROBE_URL)

    assert res.status_code == status.HTTP_200_OK
    renewed = Session.objects.get(session_key=key).expire_date
    assert renewed > timezone.now() + timedelta(minutes=20)


# --- Absolute lifetime --------------------------------------------------------


@pytest.mark.security
@pytest.mark.django_db
def test_session_within_absolute_lifetime_is_accepted(api, user):
    # Boundary check: one hour before the absolute limit must still work.
    # Without it, a middleware that always logs out would pass the other tests.
    _logged_in(api)
    session = api.session
    session["login_at"] = int(timezone.now().timestamp()) - (settings.SESSION_ABSOLUTE_AGE - 3600)
    session.save()

    with override_settings(ROOT_URLCONF=PROBE_URLCONF):
        res = api.get(PROBE_URL)

    assert res.status_code == status.HTTP_200_OK


@pytest.mark.security
@pytest.mark.django_db
def test_session_past_absolute_lifetime_is_logged_out_even_if_active(api, user):
    # The absolute limit must end a session that is still being used. The idle
    # window is kept open on purpose, so only the absolute check can cause the 403.
    _logged_in(api)
    session = api.session
    session["login_at"] = int(timezone.now().timestamp()) - (settings.SESSION_ABSOLUTE_AGE + 1)
    session.save()
    Session.objects.filter(session_key=_session_key(api)).update(
        expire_date=timezone.now() + timedelta(minutes=5)
    )

    with override_settings(ROOT_URLCONF=PROBE_URLCONF):
        res = api.get(PROBE_URL)

    assert res.status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.security
@pytest.mark.django_db
def test_absolute_expiry_ends_the_session_for_good(api, user):
    # Once expired, the session is flushed. The second request, with the same
    # cookie, must also be refused, so a stolen cookie cannot be replayed.
    _logged_in(api)
    key = _session_key(api)
    session = api.session
    session["login_at"] = int(timezone.now().timestamp()) - (settings.SESSION_ABSOLUTE_AGE + 1)
    session.save()
    Session.objects.filter(session_key=key).update(
        expire_date=timezone.now() + timedelta(minutes=5)
    )

    with override_settings(ROOT_URLCONF=PROBE_URLCONF):
        api.get(PROBE_URL)  # first request ends the session
        res = api.get(PROBE_URL)  # second request must still be refused

    assert res.status_code == status.HTTP_403_FORBIDDEN


# --- Rate limiting ------------------------------------------------------------


@pytest.mark.security
@pytest.mark.django_db
def test_sixth_attempt_within_a_minute_returns_429_with_retry_after(api, user):
    # Five failed attempts use up the 5/min allowance. The sixth attempt, even
    # with the correct password, must be refused. This blocks password guessing.
    for _ in range(5):
        res = _login(api, password=WRONG_PASSWORD)
        assert res.status_code == status.HTTP_400_BAD_REQUEST

    res = _login(api)

    assert res.status_code == status.HTTP_429_TOO_MANY_REQUESTS
    assert "Retry-After" in res.headers


@pytest.mark.security
@pytest.mark.django_db
def test_successful_attempts_also_count_toward_the_limit(api, user):
    # The limit counts every attempt, not only failures. Otherwise a script that
    # logs in correctly each time could keep guessing in between.
    for _ in range(5):
        assert _login(api).status_code == status.HTTP_200_OK

    res = _login(api)

    assert res.status_code == status.HTTP_429_TOO_MANY_REQUESTS
