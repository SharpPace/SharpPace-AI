"""User services (Tasks 2.02 to 2.06).

Business rules for registration, sign-in, sign-out, password change, password
reset and email verification. Views pass validated input only. Email copy is in
user/emails.py.
"""

import logging
import uuid

from django.conf import settings
from django.contrib.auth import (
    authenticate,
    get_user_model,
    login,
    logout,
    update_session_auth_hash,
)
from django.contrib.auth.tokens import default_token_generator
from django.contrib.sessions.models import Session
from django.core import signing
from django.utils import timezone
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from rest_framework import status

from core.exceptions import DomainError
from user.emails import send_password_reset_email, send_verification_email
from user.models import normalize_email

logger = logging.getLogger(__name__)

SESSION_LOGIN_AT_KEY = "login_at"
EMAIL_VERIFICATION_SALT = "user.email_verification"  # separates these tokens from reset tokens (V3)


class InvalidCredentialsError(DomainError):
    """Unknown email, wrong password, or inactive account. Maps to HTTP 400."""

    status_code = status.HTTP_400_BAD_REQUEST
    code = "invalid_credentials"

    def __init__(self):
        super().__init__("Invalid email or password.")


class InvalidCurrentPasswordError(DomainError):
    """The current password given to a password change is wrong. Maps to HTTP 400."""

    status_code = status.HTTP_400_BAD_REQUEST
    code = "invalid_current_password"

    def __init__(self):
        super().__init__("Current password is incorrect.")


class InvalidResetLinkError(DomainError):
    """Any invalid, expired or used reset link. One answer for all causes (P8)."""

    status_code = status.HTTP_400_BAD_REQUEST
    code = "invalid_reset_link"

    def __init__(self):
        super().__init__("This password reset link is invalid or has expired.")


class InvalidVerificationLinkError(DomainError):
    """Any invalid, expired or used verification link. One answer for all causes (V6)."""

    status_code = status.HTTP_400_BAD_REQUEST
    code = "invalid_verification_link"

    def __init__(self):
        super().__init__("This verification link is invalid or has expired.")


def _decode_uid(uid):
    """Return the public id in a URL-safe base64 `uid`, or None if it is malformed."""
    try:
        return uuid.UUID(force_str(urlsafe_base64_decode(uid)))
    except ValueError:
        return None


def _send_verification_email(user):
    """Build the link and send it (V8). A send failure is logged and not raised (E5).

    The link and token are never logged. The log names the public id only.
    """
    uid = urlsafe_base64_encode(force_bytes(user.public_id))
    token = signing.dumps({"pid": str(user.public_id)}, salt=EMAIL_VERIFICATION_SALT)
    link = f"{settings.FRONTEND_URL}/verify-email?uid={uid}&token={token}"
    try:
        send_verification_email(email=user.email, link=link)
    except Exception:
        # Deliberate broad catch (E5). The link and token are never logged.
        logger.exception("Verification email failed for account %s", user.public_id)


def register_user(*, email, password):
    """Create an active, unprivileged, unverified account and send its verification link (V2, V8).

    create_user forces is_staff and is_superuser to False and runs
    AUTH_PASSWORD_VALIDATORS again. Email is normalized by the model. A send
    failure does not fail registration (E5).
    """
    user = get_user_model().objects.create_user(email=email, password=password)
    _send_verification_email(user)
    return user


def login_user(request, *, email, password):
    """Authenticate, cycle the session key, and record the login time.

    authenticate() returns None for an unknown email, a wrong password, or an
    inactive account. ModelBackend also hashes the password for unknown emails,
    so the timing is close for the two cases. All three raise the same error.
    """
    user = authenticate(request, username=normalize_email(email), password=password)
    if user is None:
        raise InvalidCredentialsError()
    login(request, user)
    request.session[SESSION_LOGIN_AT_KEY] = int(timezone.now().timestamp())
    return user


def logout_user(request):
    """End the current session (decision K2) and clear its cookie (K4).

    Django's logout() flushes the session and clears the cookie. For an expired
    session, Django has already dropped the session key, so flush() deletes
    nothing. The row named by the cookie is therefore deleted as well (K4, option B).
    That covers idle-expired rows too. A forged or missing cookie matches no row,
    and other sessions of the same user are not touched.
    """
    cookie_key = request.COOKIES.get(settings.SESSION_COOKIE_NAME)
    logout(request)
    if cookie_key:
        Session.objects.filter(session_key=cookie_key).delete()


def change_password(request, *, current_password, new_password):
    """Change the password of the signed-in user (P1).

    The current password is checked first. update_session_auth_hash rotates the
    session key and keeps this session valid. The session hash changes with the
    password, so every other session of the user stops working (P7).
    """
    user = request.user
    if not user.check_password(current_password):
        raise InvalidCurrentPasswordError()
    user.set_password(new_password)
    user.save(update_fields=["password"])
    update_session_auth_hash(request, user)


def request_password_reset(*, email):
    """Email a reset link to an active account (P4, E5).

    For an unknown or deactivated email this does nothing. The caller answers 202
    in every case, so the response never reveals whether the account exists.

    A send failure for a known account is logged, not raised (E5). Raising would
    return 500 only for known accounts, which reveals them. The user can request
    again, within the P3 throttle.
    """
    user = get_user_model().objects.filter(email=normalize_email(email), is_active=True).first()
    if user is None:
        return
    uid = urlsafe_base64_encode(force_bytes(user.public_id))
    token = default_token_generator.make_token(user)
    link = f"{settings.FRONTEND_URL}/reset-password?uid={uid}&token={token}"
    try:
        send_password_reset_email(email=user.email, link=link)
    except Exception:
        # Deliberate broad catch (E5). The link and token are never logged.
        logger.exception("Password reset email failed for account %s", user.public_id)


def user_for_reset_link(*, uid, token):
    """Return the account a reset link belongs to, or raise InvalidResetLinkError (P8).

    The check covers: the uid decodes, the account exists and is active, and the
    token matches. The token is bound to the password hash, so it stops matching
    once the password has changed (single use). It also expires after
    PASSWORD_RESET_TIMEOUT seconds (P5).
    """
    public_id = _decode_uid(uid)
    if public_id is None:
        raise InvalidResetLinkError()
    user = get_user_model().objects.filter(public_id=public_id, is_active=True).first()
    if user is None or not default_token_generator.check_token(user, token):
        raise InvalidResetLinkError()
    return user


def complete_password_reset(user, *, new_password):
    """Set the new password after a valid reset link (P6, P7).

    The reset does not sign the user in. Changing the password also ends every
    existing session of the user, because the session hash changes.
    """
    user.set_password(new_password)
    user.save(update_fields=["password"])


def resend_verification_email(user):
    """Send a new verification link to a signed-in account (V5).

    A verified account gets nothing. The caller still answers 202, so a repeat
    request is not an error.
    """
    if user.is_verified:
        return
    _send_verification_email(user)


def verify_email(*, uid, token):
    """Mark the account verified, or raise InvalidVerificationLinkError (V3, V6).

    The checks, in order: the uid decodes, the account exists and is active, the
    account is not yet verified, the signature is valid and not older than
    EMAIL_VERIFICATION_TIMEOUT, and the token names the same account.

    The update is one conditional statement. Two identical requests at the same
    moment cannot both succeed, so the link works once (V3).
    """
    public_id = _decode_uid(uid)
    if public_id is None:
        raise InvalidVerificationLinkError()
    user = get_user_model().objects.filter(public_id=public_id, is_active=True).first()
    if user is None or user.is_verified:
        raise InvalidVerificationLinkError()
    try:
        payload = signing.loads(
            token,
            salt=EMAIL_VERIFICATION_SALT,
            max_age=settings.EMAIL_VERIFICATION_TIMEOUT,
        )
    except signing.BadSignature:
        # SignatureExpired is a subclass of BadSignature, so expiry lands here too.
        raise InvalidVerificationLinkError() from None
    if not isinstance(payload, dict) or payload.get("pid") != str(user.public_id):
        raise InvalidVerificationLinkError()
    updated = (
        get_user_model()
        .objects.filter(pk=user.pk, is_verified=False)
        .update(is_verified=True, updated_at=timezone.now())
    )
    if updated == 0:
        raise InvalidVerificationLinkError()
