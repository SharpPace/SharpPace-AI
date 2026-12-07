"""Google sign-in service (Task 2.09).

Verifies a Google ID token, links it to an account (G5), and starts a session
through user/services.py. Audit rows are written by the view through
user/services.py, not from this module (the structure test forbids domain apps
from importing each other).
"""

import logging

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from google.auth.exceptions import GoogleAuthError, TransportError
from google.auth.transport.requests import Request as GoogleRequest
from google.oauth2 import id_token as google_id_token
from rest_framework import status

from accounts.models import SocialAccount
from core.exceptions import DomainError
from user.models import normalize_email
from user.services import AccountInactiveError, start_session

logger = logging.getLogger(__name__)

GOOGLE_PROVIDER = SocialAccount.PROVIDER_GOOGLE
GOOGLE_ISSUERS = {"accounts.google.com", "https://accounts.google.com"}


class GoogleSignInUnavailableError(DomainError):
    """Google sign-in is not configured, or Google could not be reached (G4). Maps to HTTP 503."""

    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    code = "google_sign_in_unavailable"

    def __init__(self):
        super().__init__("Google sign-in is not available.")


class InvalidGoogleTokenError(DomainError):
    """The Google ID token failed verification or lacks a subject or email (G2, G3). Maps to HTTP 400."""

    status_code = status.HTTP_400_BAD_REQUEST
    code = "invalid_google_token"

    def __init__(self):
        super().__init__("The Google sign-in token is invalid.")


class GoogleEmailNotVerifiedError(DomainError):
    """Google does not confirm the address on the token (G3). Maps to HTTP 400."""

    status_code = status.HTTP_400_BAD_REQUEST
    code = "google_email_not_verified"

    def __init__(self):
        super().__init__("The Google account email is not verified.")


class GoogleAccountNotLinkedError(DomainError):
    """A password account already uses this address, and no link exists (G5). Maps to HTTP 400."""

    status_code = status.HTTP_400_BAD_REQUEST
    code = "google_account_not_linked"

    def __init__(self):
        super().__init__(
            "This email address is registered with a password. Sign in with the password."
        )


def verify_google_id_token(token):
    """Return the verified claims of a Google ID token (G2, G3, G4).

    The library checks the signature, the audience (the configured client id),
    and the expiry. It raises ValueError for those and GoogleAuthError for an
    invalid issuer. A TransportError means Google could not be reached, which is
    a service outage (503), not a bad token. It is logged by exception type only,
    so the token never reaches the log. The issuer is checked again here (G3).
    """
    try:
        claims = google_id_token.verify_oauth2_token(
            token,
            GoogleRequest(),
            audience=settings.GOOGLE_CLIENT_ID,
        )
    except TransportError as exc:
        logger.error("Google token verification could not reach Google (%s).", type(exc).__name__)
        raise GoogleSignInUnavailableError() from None
    except (ValueError, GoogleAuthError):
        raise InvalidGoogleTokenError() from None
    if claims.get("iss") not in GOOGLE_ISSUERS:
        raise InvalidGoogleTokenError()
    return claims


def _create_linked_user(email, subject):
    """Create a verified, passwordless account and its link, or refuse if the address is taken (G5).

    A concurrent first sign-in with the same subject can create the link between
    the lookup and this insert. In that case the existing account is returned,
    not refused.
    """
    user_model = get_user_model()
    if user_model.objects.filter(email__iexact=email).exists():
        raise GoogleAccountNotLinkedError()
    try:
        with transaction.atomic():
            user = user_model.objects.create_user(email=email, password=None, is_verified=True)
            SocialAccount.objects.create(provider=GOOGLE_PROVIDER, uid=subject, user=user)
    except IntegrityError:
        link = (
            SocialAccount.objects.select_related("user")
            .filter(provider=GOOGLE_PROVIDER, uid=subject)
            .first()
        )
        if link is not None:
            return link.user
        raise GoogleAccountNotLinkedError() from None
    return user


def sign_in_with_google(request, *, id_token):
    """Sign in with a Google ID token, linking or creating the account (G1 to G7).

    The order: configuration, verification (G2, G3), subject and email present,
    email_verified (G3), the link (G5), the active check (G6), and the session (G7).
    """
    if not settings.GOOGLE_CLIENT_ID:
        raise GoogleSignInUnavailableError()
    claims = verify_google_id_token(id_token)
    subject = claims.get("sub")
    email = claims.get("email")
    if not isinstance(subject, str) or not subject or not isinstance(email, str) or not email:
        raise InvalidGoogleTokenError()
    if claims.get("email_verified") is not True:
        raise GoogleEmailNotVerifiedError()
    email = normalize_email(email)
    link = (
        SocialAccount.objects.select_related("user")
        .filter(provider=GOOGLE_PROVIDER, uid=subject)
        .first()
    )
    user = link.user if link is not None else _create_linked_user(email, subject)
    if not user.is_active:
        raise AccountInactiveError()
    start_session(request, user)
    return user
