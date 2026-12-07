"""Task 2.05 — Password reset tests.

Routes:
- `POST /api/v1/auth/password/reset/`          request a reset email
- `POST /api/v1/auth/password/reset/confirm/`  set a new password with the emailed link

Status: red. Written first, per CLAUDE.md section 4. The routes and services
do not exist yet, so these tests fail until the owner incorporates the 2.05
code. Each failure is an assertion on the missing route (404), the missing
import, or the missing setting, not a fixture or environment error.

Behaviour these tests protect (proposal decisions P4 to P9):

Request (P4):
- A known, active account gets one email. The request returns `202` with no body.
- An unknown email and a deactivated account get the same `202` and the same
  body, and no email is sent. The response never reveals whether an account
  exists (anti-enumeration).
- The email link points at `FRONTEND_URL` `/reset-password` and carries the
  account's public id (not the database pk) and the token. The email never
  contains the password hash.
- Six requests within a minute from one IP return `429` on the sixth.

Confirm (P5 to P8):
- A valid link and a valid new password return `204`. The user is not signed in.
- A token works once. Reusing it returns `400` with `invalid_reset_link`.
- A token expires after `PASSWORD_RESET_TIMEOUT` (one hour, P5).
- A tampered token, an unknown account, a malformed uid, a deactivated account
  and a token issued before a password change all return the same `400`.
- A weak new password returns `400` with a `new_password` field error, and the
  token is not used up, so a later valid attempt still works.
- After a successful reset, every existing session of that user is invalid (P7).
- Anonymous POSTs without a CSRF token return `403` (P9, same rule as L6 and K5).

Unit tests need no database. Tests marked `django_db` need the Compose
PostgreSQL service on the port set in .env.

Run from the repo root:  scripts/run-backend-tests.ps1 user/tests/test_password_reset.py
Or from backend/app/:    python -m pytest user/tests/test_password_reset.py
"""

import base64
from datetime import datetime, timedelta
from unittest import mock

import pytest
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.core import mail
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from rest_framework import status
from rest_framework.test import APIClient

from user.tests.helpers import (
    EMAIL,
    NEW_PASSWORD,
    PASSWORD,
    PASSWORD_CHANGE_URL,
    RESET_CONFIRM_URL,
    RESET_REQUEST_URL,
    authenticated_session,
    inactive_user,
    password_is,
    probe,
    reset_link_params,
)

INVALID_LINK_CODE = "invalid_reset_link"
INVALID_LINK_DETAIL = "This password reset link is invalid or has expired."
UNKNOWN_EMAIL = "nobody@example.com"
WEAK_PASSWORD = "short1"  # noqa: S105 - test fixture, fails MinimumLengthValidator
THIRD_PASSWORD = "Third-Strong-Pass-99"  # noqa: S105 - test fixture


def _request_reset(client, email=EMAIL):
    """POST a reset request. Returns the response without asserting anything."""
    return client.post(RESET_REQUEST_URL, {"email": email}, format="json")


def _confirm(client, uid, token, new_password=NEW_PASSWORD):
    """POST a reset confirmation. Returns the response without asserting anything."""
    return client.post(
        RESET_CONFIRM_URL,
        {"uid": uid, "token": token, "new_password": new_password},
        format="json",
    )


def _tamper(token):
    """Change the last character of a token so it no longer matches."""
    return token[:-1] + ("a" if token[-1] != "a" else "b")


# --- Configuration ------------------------------------------------------------


@pytest.mark.unit
def test_reset_token_lifetime_is_one_hour():
    # Decision P5. Django's default is three days.
    assert settings.PASSWORD_RESET_TIMEOUT == 60 * 60


@pytest.mark.unit
def test_frontend_url_setting_is_configured():
    # Links are built from FRONTEND_URL, never a hardcoded host (Amos email pattern).
    # Checked for shape only, so an environment override still passes.
    assert settings.FRONTEND_URL.startswith(("http://", "https://"))
    assert not settings.FRONTEND_URL.endswith("/")


@pytest.mark.unit
def test_reset_services_are_importable():
    # The logic lives in user/services.py, not in the view (CLAUDE.md 5a).
    from user.services import complete_password_reset, request_password_reset  # noqa: F401


# --- Request ------------------------------------------------------------------


@pytest.mark.django_db
def test_known_email_returns_202_with_empty_body_and_sends_one_email(api, user):
    res = _request_reset(api)

    assert res.status_code == status.HTTP_202_ACCEPTED
    assert res.content == b""
    assert len(mail.outbox) == 1
    assert mail.outbox[0].to == [EMAIL]


@pytest.mark.security
@pytest.mark.django_db
def test_unknown_email_gets_202_and_no_email(api):
    # Anti-enumeration (P4): the answer must not reveal whether the account exists.
    res = _request_reset(api, email=UNKNOWN_EMAIL)

    assert res.status_code == status.HTTP_202_ACCEPTED
    assert res.content == b""
    assert mail.outbox == []


@pytest.mark.security
@pytest.mark.django_db
def test_known_and_unknown_email_responses_are_identical(user):
    known = _request_reset(APIClient(), email=EMAIL)
    unknown = _request_reset(APIClient(), email=UNKNOWN_EMAIL)

    assert known.status_code == unknown.status_code == status.HTTP_202_ACCEPTED
    assert known.content == unknown.content


@pytest.mark.security
@pytest.mark.django_db
def test_deactivated_account_gets_202_and_no_email(api):
    account = inactive_user()

    res = _request_reset(api, email=account.email)

    assert res.status_code == status.HTTP_202_ACCEPTED
    assert mail.outbox == []


@pytest.mark.security
@pytest.mark.django_db
def test_email_link_carries_the_public_id_not_the_pk(api, user):
    # The database pk is sequential and must not appear in a link.
    assert _request_reset(api).status_code == status.HTTP_202_ACCEPTED

    uid, token = reset_link_params()
    padded = uid + "=" * (-len(uid) % 4)
    decoded = base64.urlsafe_b64decode(padded).decode()

    assert decoded == str(user.public_id)
    assert decoded != str(user.pk)
    assert token


@pytest.mark.django_db
def test_email_link_points_at_the_frontend_reset_route(api, user):
    assert _request_reset(api).status_code == status.HTTP_202_ACCEPTED

    expected_prefix = f"{settings.FRONTEND_URL}/reset-password?uid="
    assert expected_prefix in mail.outbox[0].body


@pytest.mark.security
@pytest.mark.django_db
def test_email_never_contains_the_password_hash(api, user):
    assert _request_reset(api).status_code == status.HTTP_202_ACCEPTED

    assert user.password not in mail.outbox[0].body
    assert user.password not in mail.outbox[0].subject


@pytest.mark.django_db
@pytest.mark.parametrize("payload", [{}, {"email": ""}, {"email": "not-an-email"}])
def test_invalid_email_input_returns_400(api, payload):
    res = api.post(RESET_REQUEST_URL, payload, format="json")

    assert res.status_code == status.HTTP_400_BAD_REQUEST


@pytest.mark.security
@pytest.mark.django_db
def test_repeated_reset_requests_are_throttled(api, user):
    # Five requests in a minute from one IP are allowed. The sixth returns 429.
    for _ in range(5):
        assert _request_reset(api).status_code == status.HTTP_202_ACCEPTED

    res = _request_reset(api)

    assert res.status_code == status.HTTP_429_TOO_MANY_REQUESTS


@pytest.mark.security
@pytest.mark.django_db
def test_reset_request_without_csrf_token_is_refused(csrf_api, user):
    # Decision P9, same rule as anonymous login and registration (L6, D2).
    res = _request_reset(csrf_api)

    assert res.status_code == status.HTTP_403_FORBIDDEN
    assert mail.outbox == []


@pytest.mark.django_db
def test_get_is_not_allowed_on_reset_request(api):
    res = api.get(RESET_REQUEST_URL)

    assert res.status_code == status.HTTP_405_METHOD_NOT_ALLOWED


# --- Confirm: valid link ------------------------------------------------------


@pytest.mark.django_db
def test_valid_link_and_new_password_return_204_with_empty_body(api, user):
    assert _request_reset(api).status_code == status.HTTP_202_ACCEPTED
    uid, token = reset_link_params()

    res = _confirm(api, uid, token)

    assert res.status_code == status.HTTP_204_NO_CONTENT
    assert res.content == b""


@pytest.mark.django_db
def test_new_password_logs_in_and_old_password_is_refused(api, user):
    assert _request_reset(api).status_code == status.HTTP_202_ACCEPTED
    uid, token = reset_link_params()
    assert _confirm(api, uid, token).status_code == status.HTTP_204_NO_CONTENT

    assert password_is(NEW_PASSWORD) is True
    assert password_is(PASSWORD) is False


@pytest.mark.security
@pytest.mark.django_db
def test_confirm_does_not_sign_the_user_in(api, user):
    # Decision P6: sign-in is a separate step, as for registration (D6).
    assert _request_reset(api).status_code == status.HTTP_202_ACCEPTED
    uid, token = reset_link_params()
    assert _confirm(api, uid, token).status_code == status.HTTP_204_NO_CONTENT

    assert probe(api).status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.security
@pytest.mark.django_db
def test_reset_ends_every_existing_session(user):
    # Decision P7: a reset may follow a stolen session, so every session ends.
    session = authenticated_session(APIClient(), user)
    assert probe(session).status_code == status.HTTP_200_OK
    assert _request_reset(APIClient()).status_code == status.HTTP_202_ACCEPTED
    uid, token = reset_link_params()

    assert _confirm(APIClient(), uid, token).status_code == status.HTTP_204_NO_CONTENT

    assert probe(session).status_code == status.HTTP_403_FORBIDDEN


# --- Confirm: token rules -----------------------------------------------------


@pytest.mark.security
@pytest.mark.django_db
def test_reused_token_is_refused(api, user):
    # Token reuse prevention: a link works once.
    assert _request_reset(api).status_code == status.HTTP_202_ACCEPTED
    uid, token = reset_link_params()
    assert _confirm(api, uid, token).status_code == status.HTTP_204_NO_CONTENT

    res = _confirm(api, uid, token, new_password=THIRD_PASSWORD)

    assert res.status_code == status.HTTP_400_BAD_REQUEST
    assert res.data["code"] == INVALID_LINK_CODE


@pytest.mark.security
@pytest.mark.django_db
def test_expired_token_is_refused(api, user):
    # Decision P5: the link is valid for PASSWORD_RESET_TIMEOUT seconds.
    assert _request_reset(api).status_code == status.HTTP_202_ACCEPTED
    uid, token = reset_link_params()
    later = datetime.now() + timedelta(seconds=settings.PASSWORD_RESET_TIMEOUT + 1)

    with mock.patch.object(PasswordResetTokenGenerator, "_now", return_value=later):
        res = _confirm(api, uid, token)

    assert res.status_code == status.HTTP_400_BAD_REQUEST
    assert res.data["code"] == INVALID_LINK_CODE


@pytest.mark.security
@pytest.mark.django_db
def test_tampered_token_is_refused(api, user):
    assert _request_reset(api).status_code == status.HTTP_202_ACCEPTED
    uid, token = reset_link_params()

    res = _confirm(api, uid, _tamper(token))

    assert res.status_code == status.HTTP_400_BAD_REQUEST
    assert res.data["code"] == INVALID_LINK_CODE


@pytest.mark.security
@pytest.mark.django_db
def test_token_is_refused_after_the_password_changes(api, user):
    # The token is tied to the password hash, so changing the password (by any
    # route) makes an older link useless.
    assert _request_reset(api).status_code == status.HTTP_202_ACCEPTED
    uid, token = reset_link_params()
    authenticated_session(api, user)
    changed = api.post(
        PASSWORD_CHANGE_URL,
        {"current_password": PASSWORD, "new_password": "Changed-Strong-Pass-5"},
        format="json",
    )
    assert changed.status_code == status.HTTP_204_NO_CONTENT

    res = _confirm(APIClient(), uid, token)

    assert res.status_code == status.HTTP_400_BAD_REQUEST
    assert res.data["code"] == INVALID_LINK_CODE


@pytest.mark.security
@pytest.mark.django_db
def test_link_for_an_account_deactivated_after_the_email_is_refused(api):
    # The reset email went out while the account was active. It was then deactivated.
    account = get_user_model().objects.create_user(email=EMAIL, password=PASSWORD)
    assert _request_reset(api).status_code == status.HTTP_202_ACCEPTED
    uid, token = reset_link_params()
    account.is_active = False
    account.save(update_fields=["is_active"])

    res = _confirm(api, uid, token)

    assert res.status_code == status.HTTP_400_BAD_REQUEST
    assert res.data["code"] == INVALID_LINK_CODE


@pytest.mark.security
@pytest.mark.django_db
def test_invalid_links_all_get_the_same_response(api, user):
    # Decision P8: one answer for every invalid link, so nothing leaks about
    # which part was wrong.
    assert _request_reset(api).status_code == status.HTTP_202_ACCEPTED
    uid, token = reset_link_params()
    tampered = _confirm(APIClient(), uid, _tamper(token))
    unknown_uid = urlsafe_base64_encode(force_bytes("00000000-0000-0000-0000-000000000000"))
    unknown = _confirm(APIClient(), unknown_uid, token)
    malformed = _confirm(APIClient(), "%%%not-base64%%%", token)

    for res in (tampered, unknown, malformed):
        assert res.status_code == status.HTTP_400_BAD_REQUEST
        assert res.data["detail"] == INVALID_LINK_DETAIL
        assert res.data["code"] == INVALID_LINK_CODE


# --- Confirm: new password and input ------------------------------------------


@pytest.mark.django_db
def test_weak_new_password_returns_400_and_keeps_the_token_usable(api, user):
    assert _request_reset(api).status_code == status.HTTP_202_ACCEPTED
    uid, token = reset_link_params()

    weak = _confirm(api, uid, token, new_password=WEAK_PASSWORD)

    assert weak.status_code == status.HTTP_400_BAD_REQUEST
    assert "new_password" in weak.data
    assert password_is(PASSWORD) is True

    good = _confirm(APIClient(), uid, token)

    assert good.status_code == status.HTTP_204_NO_CONTENT


@pytest.mark.django_db
@pytest.mark.parametrize("payload", [{}, {"uid": "x"}, {"token": "x"}, {"uid": "", "token": ""}])
def test_missing_confirm_fields_return_400(api, payload):
    body = {"new_password": NEW_PASSWORD, **payload}

    res = api.post(RESET_CONFIRM_URL, body, format="json")

    assert res.status_code == status.HTTP_400_BAD_REQUEST


@pytest.mark.security
@pytest.mark.django_db
def test_confirm_without_csrf_token_is_refused_and_keeps_password(csrf_api, user):
    # Decision P9, same rule as anonymous login and registration.
    assert _request_reset(APIClient()).status_code == status.HTTP_202_ACCEPTED
    uid, token = reset_link_params()

    res = _confirm(csrf_api, uid, token)

    assert res.status_code == status.HTTP_403_FORBIDDEN
    assert password_is(PASSWORD) is True


@pytest.mark.security
@pytest.mark.django_db
def test_repeated_confirm_attempts_are_throttled(api):
    # Five attempts in a minute from one IP are allowed. The sixth returns 429.
    for _ in range(5):
        assert _confirm(api, "x", "x").status_code == status.HTTP_400_BAD_REQUEST

    res = _confirm(api, "x", "x")

    assert res.status_code == status.HTTP_429_TOO_MANY_REQUESTS


@pytest.mark.django_db
def test_get_is_not_allowed_on_confirm(api):
    res = api.get(RESET_CONFIRM_URL)

    assert res.status_code == status.HTTP_405_METHOD_NOT_ALLOWED
