"""Task 2.06 — Email verification tests.

Routes:
- `POST /api/v1/auth/email/verify/`         confirm an address with the emailed link (anonymous)
- `POST /api/v1/auth/email/verify/resend/`  send a new link to the signed-in user

Status: red. Written first, per CLAUDE.md section 4. The model field, routes,
services and settings do not exist yet, so these tests fail until the owner
incorporates the 2.06 code. Each failure is a missing field, route, import or
setting, not a fixture or environment error. Tests marked "guard" describe
behaviour that must stay true and may already pass.

Behaviour these tests protect (proposal decisions V1 to V8):

Model and registration (V1, V2):
- A new account is unverified (`is_verified` is False).
- Registration sends one verification email to the new address. The response
  shape is unchanged. A failed send does not fail registration (E5 rule).

Verify (V3 to V6):
- A valid link (`uid` and `token`) returns `204`, sets `is_verified`, and does not
  sign the user in.
- A link works once. Reusing it returns `400` with `invalid_verification_link`.
- A link expires after `EMAIL_VERIFICATION_TIMEOUT` (24 hours, V4).
- A tampered token, a malformed uid, an unknown account, a deactivated account, and
  a password-reset token all return the same `400`. A password-reset token is not a
  verification token (separate salt).
- Verify is anonymous and CSRF-protected for anonymous POSTs (`403` without a token).
- Six requests from one IP within a minute return `429` on the sixth.

Resend (V5, V6):
- A signed-in unverified user gets one email and `202` with no body.
- Anonymous resend returns `403` (R2 rule for unauthenticated requests).
- A verified user gets `202` and no email (duplicate request, no error).
- Four resends within a minute from one user return `429` on the fourth.
- A send failure on resend is logged, not raised (E5), and still returns `202`.
  The token is never logged.

Login (V1, V7):
- An unverified account can still sign in (verification does not gate login).
- A login does not invalidate a verification link. The token does not depend on
  `last_login`, unlike the reset token (see P5 and the 2.05 open question).

Run from the repo root:  scripts/run-backend-tests.ps1 user/tests/test_email_verification.py
Or from backend/app/:    python -m pytest user/tests/test_email_verification.py
"""

import logging
from unittest import mock

import pytest
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import mail, signing
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from rest_framework import status

from user.tests.helpers import (
    EMAIL,
    LOGOUT_URL,
    PASSWORD,
    REGISTER_URL,
    RESEND_VERIFICATION_URL,
    RESET_REQUEST_URL,
    VERIFY_EMAIL_URL,
    authenticated_session,
    inactive_user,
    logged_in,
    login,
    probe,
    reset_link_params,
)

NEW_EMAIL = "bob@example.com"


def _register(client, email=NEW_EMAIL):
    return client.post(
        REGISTER_URL,
        {"email": email, "password": PASSWORD},
        format="json",
    )


def _verify(client, uid, token):
    return client.post(VERIFY_EMAIL_URL, {"uid": uid, "token": token}, format="json")


def _issue_link(client, email=EMAIL, password=PASSWORD):
    """Sign in, request a verification email, and return its (uid, token)."""
    logged_in(client, email=email, password=password)
    res = client.post(RESEND_VERIFICATION_URL, format="json")
    assert res.status_code == status.HTTP_202_ACCEPTED, res.content
    return reset_link_params()


def _is_verified(email=EMAIL):
    return get_user_model().objects.get(email=email).is_verified


# ---------------------------------------------------------------------------
# Model, settings and registration (V1, V2)
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_new_account_is_unverified(user):
    assert user.is_verified is False


@pytest.mark.django_db
def test_verification_lifetime_is_24_hours():
    assert settings.EMAIL_VERIFICATION_TIMEOUT == 60 * 60 * 24


@pytest.mark.django_db
def test_registration_sends_one_verification_email(api):
    mail.outbox.clear()
    res = _register(api)
    assert res.status_code == status.HTTP_201_CREATED
    assert len(mail.outbox) == 1
    assert mail.outbox[0].to == [NEW_EMAIL]


@pytest.mark.django_db
def test_verification_email_link_points_at_frontend_with_uid_and_token(api):
    mail.outbox.clear()
    _register(api)
    body = mail.outbox[0].body
    assert f"{settings.FRONTEND_URL}/verify-email?uid=" in body
    assert "&token=" in body


@pytest.mark.django_db
def test_verification_email_has_html_alternative_with_same_link(api):
    mail.outbox.clear()
    _register(api)
    message = mail.outbox[0]
    assert len(message.alternatives) == 1
    html, mimetype = message.alternatives[0]
    assert mimetype == "text/html"
    assert "/verify-email?uid=" in html


@pytest.mark.django_db
def test_verification_email_never_contains_password_or_hash(api):
    mail.outbox.clear()
    _register(api)
    message = mail.outbox[0]
    user = get_user_model().objects.get(email=NEW_EMAIL)
    for text in (message.body, message.alternatives[0][0]):
        assert PASSWORD not in text
        assert user.password not in text


@pytest.mark.django_db
def test_registration_response_shape_is_unchanged(api):
    """Guard: the account payload stays `email` and `public_id` (2.02, 2.03)."""
    res = _register(api)
    assert res.status_code == status.HTTP_201_CREATED
    assert set(res.json()) == {"email", "public_id"}


@pytest.mark.django_db
def test_registration_succeeds_when_verification_email_fails(api, caplog):
    """A send failure does not fail registration (E5). The account is still created."""
    caplog.set_level(logging.ERROR)
    with mock.patch("core.email.EmailMultiAlternatives.send", side_effect=OSError("smtp down")):
        res = _register(api)
    assert res.status_code == status.HTTP_201_CREATED
    assert get_user_model().objects.filter(email=NEW_EMAIL).exists()


# ---------------------------------------------------------------------------
# Verify (V3 to V6)
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_valid_link_marks_account_verified(api, user):
    uid, token = _issue_link(api)
    res = _verify(api, uid, token)
    assert res.status_code == status.HTTP_204_NO_CONTENT
    assert _is_verified() is True


@pytest.mark.django_db
def test_verify_does_not_sign_the_user_in(api, user):
    uid, token = _issue_link(api)
    api.post(LOGOUT_URL, format="json")
    res = _verify(api, uid, token)
    assert res.status_code == status.HTTP_204_NO_CONTENT
    assert probe(api).status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
def test_link_can_be_used_once(api, user):
    uid, token = _issue_link(api)
    assert _verify(api, uid, token).status_code == status.HTTP_204_NO_CONTENT
    res = _verify(api, uid, token)
    assert res.status_code == status.HTTP_400_BAD_REQUEST
    assert res.json()["code"] == "invalid_verification_link"


@pytest.mark.django_db
def test_link_is_valid_just_before_expiry(api, user):
    uid, token = _issue_link(api)
    almost = _signed_at_offset(settings.EMAIL_VERIFICATION_TIMEOUT - 60)
    with mock.patch.object(signing, "time", almost):
        res = _verify(api, uid, token)
    assert res.status_code == status.HTTP_204_NO_CONTENT


@pytest.mark.django_db
def test_link_expires_after_verification_timeout(api, user):
    uid, token = _issue_link(api)
    later = _signed_at_offset(settings.EMAIL_VERIFICATION_TIMEOUT + 1)
    with mock.patch.object(signing, "time", later):
        res = _verify(api, uid, token)
    assert res.status_code == status.HTTP_400_BAD_REQUEST
    assert res.json()["code"] == "invalid_verification_link"
    assert _is_verified() is False


@pytest.mark.django_db
def test_tampered_token_is_rejected(api, user):
    uid, token = _issue_link(api)
    tampered = token[:-1] + ("A" if token[-1] != "A" else "B")
    res = _verify(api, uid, tampered)
    assert res.status_code == status.HTTP_400_BAD_REQUEST
    assert res.json()["code"] == "invalid_verification_link"


@pytest.mark.django_db
def test_malformed_uid_is_rejected(api, user):
    _uid, token = _issue_link(api)
    res = _verify(api, "not-a-real-uid", token)
    assert res.status_code == status.HTTP_400_BAD_REQUEST
    assert res.json()["code"] == "invalid_verification_link"


@pytest.mark.django_db
def test_unknown_account_gets_the_same_error(api, user):
    uid, token = _issue_link(api)
    ghost_uid = urlsafe_base64_encode(force_bytes("00000000-0000-0000-0000-000000000000"))
    res = _verify(api, ghost_uid, token)
    assert res.status_code == status.HTTP_400_BAD_REQUEST
    assert res.json()["code"] == "invalid_verification_link"


@pytest.mark.django_db
def test_deactivated_account_gets_the_same_error(api):
    account = inactive_user(email="ghost@example.com")
    uid = urlsafe_base64_encode(force_bytes(account.public_id))
    token = "unused-token"  # noqa: S105 - test fixture
    res = _verify(api, uid, token)
    assert res.status_code == status.HTTP_400_BAD_REQUEST
    assert res.json()["code"] == "invalid_verification_link"
    assert get_user_model().objects.get(email="ghost@example.com").is_verified is False


@pytest.mark.django_db
def test_password_reset_token_is_not_a_verification_token(api, user):
    """A reset link has a different salt. It must not verify an address."""
    api.post(RESET_REQUEST_URL, {"email": EMAIL}, format="json")
    uid, reset_token = reset_link_params()
    res = _verify(api, uid, reset_token)
    assert res.status_code == status.HTTP_400_BAD_REQUEST
    assert res.json()["code"] == "invalid_verification_link"
    assert _is_verified() is False


@pytest.mark.django_db
def test_already_verified_account_with_old_link_is_rejected(api, user):
    uid, token = _issue_link(api)
    _verify(api, uid, token)
    res = _verify(api, uid, token)
    assert res.status_code == status.HTTP_400_BAD_REQUEST
    assert res.json()["code"] == "invalid_verification_link"


@pytest.mark.django_db
def test_anonymous_verify_without_csrf_token_is_refused(api, csrf_api, user):
    uid, token = _issue_link(api)  # link obtained from a normal client
    res = _verify(csrf_api, uid, token)
    assert res.status_code == status.HTTP_403_FORBIDDEN
    assert _is_verified() is False


@pytest.mark.django_db
def test_verify_is_throttled_per_ip(api, user):
    uid, _token = _issue_link(api)
    statuses = [_verify(api, uid, "bad-token").status_code for _ in range(6)]
    assert statuses[:5] == [status.HTTP_400_BAD_REQUEST] * 5
    assert statuses[5] == status.HTTP_429_TOO_MANY_REQUESTS


# ---------------------------------------------------------------------------
# Resend (V5, V6)
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_resend_sends_one_email_and_returns_202(api, user):
    logged_in(api)
    mail.outbox.clear()
    res = api.post(RESEND_VERIFICATION_URL, format="json")
    assert res.status_code == status.HTTP_202_ACCEPTED
    assert res.content == b""
    assert len(mail.outbox) == 1
    assert mail.outbox[0].to == [EMAIL]


@pytest.mark.django_db
def test_resend_requires_a_session(api, user):
    res = api.post(RESEND_VERIFICATION_URL, format="json")
    assert res.status_code == status.HTTP_403_FORBIDDEN
    assert len(mail.outbox) == 0


@pytest.mark.django_db
def test_resend_for_verified_account_sends_nothing(api, user):
    uid, token = _issue_link(api)
    _verify(api, uid, token)
    mail.outbox.clear()
    res = api.post(RESEND_VERIFICATION_URL, format="json")
    assert res.status_code == status.HTTP_202_ACCEPTED
    assert len(mail.outbox) == 0


@pytest.mark.django_db
def test_latest_link_works_after_resend(api, user):
    _issue_link(api)
    uid, token = _issue_link(api)  # second request, second email
    assert len(mail.outbox) == 2
    assert _verify(api, uid, token).status_code == status.HTTP_204_NO_CONTENT


@pytest.mark.django_db
def test_resend_without_csrf_token_is_refused(csrf_api, user):
    authenticated_session(csrf_api, user)  # session without a login POST, so CSRF is not in the way
    res = csrf_api.post(RESEND_VERIFICATION_URL, format="json")
    assert res.status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
def test_resend_is_throttled_per_user(api, user):
    logged_in(api)
    statuses = [api.post(RESEND_VERIFICATION_URL, format="json").status_code for _ in range(4)]
    assert statuses[:3] == [status.HTTP_202_ACCEPTED] * 3
    assert statuses[3] == status.HTTP_429_TOO_MANY_REQUESTS


@pytest.mark.django_db
def test_resend_send_failure_is_logged_and_still_202(api, user, caplog):
    caplog.set_level(logging.ERROR)
    logged_in(api)
    with mock.patch("core.email.EmailMultiAlternatives.send", side_effect=OSError("smtp down")):
        res = api.post(RESEND_VERIFICATION_URL, format="json")
    assert res.status_code == status.HTTP_202_ACCEPTED
    assert "Verification email failed" in caplog.text
    assert "verify-email" not in caplog.text
    assert "token=" not in caplog.text


# ---------------------------------------------------------------------------
# Login interplay (V1, V7)
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_unverified_account_can_still_sign_in(api, user):
    """Guard for V1: verification does not gate login in 2.06."""
    res = login(api)
    assert res.status_code == status.HTTP_200_OK


@pytest.mark.django_db
def test_login_does_not_invalidate_verification_link(api, user):
    uid, token = _issue_link(api)
    api.post(LOGOUT_URL, format="json")
    login(api)  # updates last_login; the verification link must still work
    res = _verify(api, uid, token)
    assert res.status_code == status.HTTP_204_NO_CONTENT


# ---------------------------------------------------------------------------
# Helpers for the tests above
# ---------------------------------------------------------------------------


def _signed_at_offset(seconds):
    """A stand-in for `time` that is `seconds` ahead of now, for signing.TimestampSigner."""
    import time as real_time

    class _Clock:
        @staticmethod
        def time():
            return real_time.time() + seconds

    return _Clock
