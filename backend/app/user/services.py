"""User services (Tasks 2.02 to 2.07).

Business rules for registration, sign-in, sign-out, password change, password
reset, email verification and account lifecycle. Views pass validated input
only. Email copy is in user/emails.py.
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
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from rest_framework import status

from audit.models import AuditEvent
from audit.services import record_event
from core.exceptions import DomainError
from user.emails import send_password_reset_email, send_verification_email
from user.models import normalize_email

logger = logging.getLogger(__name__)

SESSION_LOGIN_AT_KEY = "login_at"
EMAIL_VERIFICATION_SALT = "user.email_verification"  # separates these tokens from reset tokens (V3)
GOOGLE_SIGN_IN_EVENT = "auth.google_sign_in"
GOOGLE_SIGN_IN_SUCCESS = AuditEvent.OUTCOME_SUCCESS
GOOGLE_SIGN_IN_FAILURE = AuditEvent.OUTCOME_FAILURE


class InvalidCredentialsError(DomainError):
    """Unknown email, wrong password, or inactive account. Maps to HTTP 400."""

    status_code = status.HTTP_400_BAD_REQUEST
    code = "invalid_credentials"

    def __init__(self):
        super().__init__("Invalid email or password.")


class InvalidCurrentPasswordError(DomainError):
    """The current password given to a password change or email change is wrong. Maps to HTTP 400."""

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
    """Any invalid, expired, superseded or used verification link. One answer for all causes (V6, A7)."""

    status_code = status.HTTP_400_BAD_REQUEST
    code = "invalid_verification_link"

    def __init__(self):
        super().__init__("This verification link is invalid or has expired.")


class EmailInUseError(DomainError):
    """The new address belongs to another account, in any letter case (A5). Maps to HTTP 400."""

    status_code = status.HTTP_400_BAD_REQUEST
    code = "email_in_use"

    def __init__(self):
        super().__init__("This email address is already in use.")


class AccountInactiveError(DomainError):
    """A lifecycle change was attempted on a deactivated account (A6). Maps to HTTP 403."""

    status_code = status.HTTP_403_FORBIDDEN
    code = "account_inactive"

    def __init__(self):
        super().__init__("This account is inactive.")


def _decode_uid(uid):
    """Return the public id in a URL-safe base64 `uid`, or None if it is malformed."""
    try:
        return uuid.UUID(force_str(urlsafe_base64_decode(uid)))
    except ValueError:
        return None


def _send_verification_email(user):
    """Build the link and send it (V8). A send failure is logged and not raised (E5).

    The token names the public id and the address it was sent to (A7), so a
    link stops working once the address changes. The link and token are never
    logged. The log names the public id only.
    """
    uid = urlsafe_base64_encode(force_bytes(user.public_id))
    token = signing.dumps(
        {"pid": str(user.public_id), "email": user.email},
        salt=EMAIL_VERIFICATION_SALT,
    )
    link = f"{settings.FRONTEND_URL}/verify-email?uid={uid}&token={token}"
    try:
        send_verification_email(email=user.email, link=link)
    except Exception:
        # Deliberate broad catch (E5). The link and token are never logged.
        logger.exception("Verification email failed for account %s", user.public_id)


def _end_sessions_of(user):
    """Delete every session row logged in as `user` (A2).

    Each row is decoded, so the cost grows with the session table. This is
    acceptable at pilot scale. Revisit if the table grows.
    """
    keys = [
        row.session_key
        for row in Session.objects.all().iterator()
        if row.get_decoded().get("_auth_user_id") == str(user.pk)
    ]
    if keys:
        Session.objects.filter(session_key__in=keys).delete()


def start_session(request, user):
    """Log `user` in and record the login time (G7, L5). Shared by password and Google sign-in.

    login() cycles the session key (session fixation protection). The login time
    is stored for the absolute-lifetime middleware (L7).
    """
    login(request, user)
    request.session[SESSION_LOGIN_AT_KEY] = int(timezone.now().timestamp())


def record_google_sign_in_event(*, outcome, user=None, reason=""):
    """Write the audit row for one Google sign-in attempt (G8). Never stores the token or claims."""
    return record_event(
        event_type=GOOGLE_SIGN_IN_EVENT,
        outcome=outcome,
        user=user,
        reason=reason,
    )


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
    start_session(request, user)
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
    """Mark the account verified, or raise InvalidVerificationLinkError (V3, V6, A7).

    The checks, in order: the uid decodes, the account exists and is active, the
    account is not yet verified, the signature is valid and not older than
    EMAIL_VERIFICATION_TIMEOUT, the token names the same account, and the token
    names the account's current address (A7).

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
    if not isinstance(payload, dict):
        raise InvalidVerificationLinkError()
    if payload.get("pid") != str(user.public_id) or payload.get("email") != user.email:
        raise InvalidVerificationLinkError()
    updated = (
        get_user_model()
        .objects.filter(pk=user.pk, is_verified=False)
        .update(is_verified=True, updated_at=timezone.now())
    )
    if updated == 0:
        raise InvalidVerificationLinkError()


def deactivate_account(user):
    """Suspend an account and end its sessions (A1, A2, A3).

    Sets is_active to False. ModelBackend then refuses the account on every
    request, and the session rows are deleted as well. Calling it twice is safe.
    """
    get_user_model().objects.filter(pk=user.pk).update(is_active=False, updated_at=timezone.now())
    user.is_active = False
    _end_sessions_of(user)


def activate_account(user):
    """Restore an account (A4). Staff use this through the admin. It has no public route.

    Sessions ended by deactivation are not revived. The account must sign in again.
    """
    get_user_model().objects.filter(pk=user.pk).update(is_active=True, updated_at=timezone.now())
    user.is_active = True


def update_profile(user, *, email, current_password):
    """Change the account email after the current password is checked (A5, A7).

    Checks, in order: the account is active (A6), the current password is
    correct. The address is normalized. An address equal to the current one is
    a no-op.

    A real change clears is_verified and sends the verification link to the new
    address only. The update runs in a savepoint, so a race between two accounts
    taking the same address (the case-insensitive unique constraint) returns
    EmailInUseError, not a 500, and the outer transaction stays usable.
    """
    if not user.is_active:
        raise AccountInactiveError()
    if not user.check_password(current_password):
        raise InvalidCurrentPasswordError()
    new_email = normalize_email(email)
    if new_email == user.email:
        return user
    try:
        with transaction.atomic():
            get_user_model().objects.filter(pk=user.pk).update(
                email=new_email,
                is_verified=False,
                updated_at=timezone.now(),
            )
    except IntegrityError:
        raise EmailInUseError() from None
    user.email = new_email
    user.is_verified = False
    _send_verification_email(user)
    return user
