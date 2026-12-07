"""Shared constants and helpers for the `user` app tests (Tasks 2.03 to 2.05).

Fixtures live in conftest.py. These are plain functions and constants that
test modules import directly.
"""

import re

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import override_settings
from django.utils import timezone

from user.services import SESSION_LOGIN_AT_KEY

LOGIN_URL = "/api/v1/auth/login/"
LOGOUT_URL = "/api/v1/auth/logout/"
PASSWORD_CHANGE_URL = "/api/v1/auth/password/change/"  # noqa: S105 - a URL, not a password
RESET_REQUEST_URL = "/api/v1/auth/password/reset/"
RESET_CONFIRM_URL = "/api/v1/auth/password/reset/confirm/"
REGISTER_URL = "/api/v1/auth/register/"
VERIFY_EMAIL_URL = "/api/v1/auth/email/verify/"  # noqa: S105 - a URL, not a password
RESEND_VERIFICATION_URL = "/api/v1/auth/email/verify/resend/"
CSRF_URL = "/api/v1/auth/csrf/"
ME_URL = "/api/v1/auth/me/"
# Protected test endpoint from urls_probe.py. It exists only in tests.
PROBE_URL = "/test-probe/whoami/"
PROBE_URLCONF = "user.tests.urls_probe"
PASSWORD = "Correct-Horse-9-battery"  # noqa: S105 - test fixture
NEW_PASSWORD = "Another-Strong-Pass-42"  # noqa: S105 - test fixture
EMAIL = "alice@example.com"

# The token group takes everything up to whitespace. Reset tokens are URL-safe base64;
# verification tokens (Task 2.06) come from django.core.signing and contain ":".
_RESET_LINK_RE = re.compile(r"uid=([A-Za-z0-9_-]+)&token=(\S+)")


def login(client, email=EMAIL, password=PASSWORD):
    """POST a login attempt. Returns the response without asserting anything."""
    return client.post(LOGIN_URL, {"email": email, "password": password}, format="json")


def logged_in(client, email=EMAIL, password=PASSWORD):
    """Log in and assert success first.

    If the login itself fails, the test reports that failure, not a confusing
    `KeyError` later.
    """
    res = login(client, email=email, password=password)
    assert res.status_code == 200, res.content
    return client


def authenticated_session(client, user):
    """Start a session for `user` the way a real login does.

    force_login skips login(), so `login_at` is stored here. Without it, the
    fail-closed absolute-lifetime middleware ends the session before the view runs.
    """
    client.force_login(user)
    session = client.session
    session[SESSION_LOGIN_AT_KEY] = int(timezone.now().timestamp())
    session.save()
    return client


def session_key(client):
    """The session id from the client's `sessionid` cookie."""
    return client.cookies["sessionid"].value


def probe(client):
    """GET the protected test endpoint. 200 means the session is still valid."""
    with override_settings(ROOT_URLCONF=PROBE_URLCONF):
        return client.get(PROBE_URL)


def password_is(password, email=EMAIL):
    """True if `password` is the stored password of the account.

    Checks the stored hash directly. It does not log in, because a login updates
    `last_login`, and the reset token is bound to that value, so a login would
    invalidate an outstanding reset link.
    """
    return get_user_model().objects.get(email=email).check_password(password)


def reset_link_params(outbox_index=-1):
    """Read `(uid, token)` from the reset email in the test outbox.

    Reads the link as a user would receive it, rather than calling the token
    generator directly. Fails with IndexError if no email was sent.
    """
    body = mail.outbox[outbox_index].body
    match = _RESET_LINK_RE.search(body)
    assert match, body
    return match.group(1), match.group(2)


def inactive_user(email="ghost@example.com"):
    """An account that exists but is deactivated."""
    user = get_user_model().objects.create_user(email=email, password=PASSWORD)
    user.is_active = False
    user.save(update_fields=["is_active"])
    return user
