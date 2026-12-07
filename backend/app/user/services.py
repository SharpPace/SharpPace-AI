"""User services (Tasks 2.02 to 2.05).

Business rules for registration, sign-in, sign-out, password change and password
reset. Views pass validated input only. Email copy is in user/emails.py.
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
from django.utils import timezone
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from rest_framework import status

from core.exceptions import DomainError
from user.emails import send_password_reset_email
from user.models import normalize_email

logger = logging.getLogger(__name__)

SESSION_LOGIN_AT_KEY = "login_at"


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


def register_user(*, email, password):
    """Create an active, unprivileged account with a hashed password.

    create_user forces is_staff and is_superuser to False and runs
    AUTH_PASSWORD_VALIDATORS again. Email is normalized by the model.
    """
    return get_user_model().objects.create_user(email=email, password=password)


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
    try:
        public_id = uuid.UUID(force_str(urlsafe_base64_decode(uid)))
    except ValueError:
        raise InvalidResetLinkError() from None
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
