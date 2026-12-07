# Task 2.09 — Google sign-in: proposal

**Phase:** 2 (Identity and authentication). **Branch:** `task/2.09-google-sign-in`, to be cut from the working tree that holds 2.07 and 2.08 (both still uncommitted). **Status:** Approved by the project owner (DEP-1, STRUCT-1, G1 to G12), with three adjustments to accounts/services.py. Implemented on task/2.09-google-sign-in. Migrations are pending the owner (section 4.11). Not committed.

**Roadmap scope (`Master-Development-Roadmap.md`, Task 2.09):** Google ID-token verification on the backend, a social account link model, account-linking rules, token verification checks, configuration of the client id, the relationship to the session strategy (2.01), and audit of sign-in events without storing tokens.

**Owner defaults applied (from your reply):** backend ID-token verification (preferred), `google-auth` as the verifier, no automatic linking to an existing password account by email, and the `audit` app created in this task.

## 1. Decisions needing owner approval first

| ID | Question | Recommendation |
|---|---|---|
| DEP-1 | **Dependency.** `google-auth` is required to verify ID tokens. Google's documented HTTP transports are `google.auth.transport.requests` (needs `requests`) and `google.auth.transport.urllib3` (needs `urllib3`). Neither is in the approved stack. | Approve `google-auth` and `requests`. `requests` is the documented default transport. Correction: my earlier note said `google-auth` alone would work with no extra package. The docs do not support that. Writing a custom standard-library transport would add code to maintain, so I do not recommend it. |
| STRUCT-1 | **App layout.** `core/tests/test_app_structure.py` lists `accounts` and `audit` in `DOMAIN_APPS`, and the test fails if one domain app imports another's modules. The sign-in view needs the audit writer. | Use this layout. The Google service and `SocialAccount` live in `accounts`. The audit helpers live in `user/services.py`, and `user` is not a domain app, so it may import `audit`. `accounts` imports `user` only. No cycle. Changing `DOMAIN_APPS` would weaken a guard, which I do not recommend. |

## 2. Decisions (proposed)

| ID | Decision (proposed) |
|---|---|
| G1 | `POST /api/v1/auth/google/` (name `auth-google`). Body `{"id_token": "..."}`. Anonymous. `csrf_protect` on the POST, as for login (L6). `GET` returns `405`. Success returns `200` with `{"email", "public_id"}` (`AccountSerializer`, as for login). The session is created as for login. |
| G2 | Verification uses `google.oauth2.id_token.verify_oauth2_token(token, GoogleRequest(), audience=settings.GOOGLE_CLIENT_ID)`. The library raises `ValueError` for a bad signature, wrong audience or expiry, and `GoogleAuthError` for an invalid issuer. Both are mapped to `invalid_google_token` (`400`). |
| G3 | After verification the service also requires `email_verified` to be `True` (the library does not check it), and sets `iss` to one of `accounts.google.com` or `https://accounts.google.com` (defence in depth). A Google-verified address is treated as verified (`User.is_verified = True`). Google sign-up sends no verification email. |
| G4 | The audience is the configured `GOOGLE_CLIENT_ID`. If it is empty, the endpoint returns `503` with `google_sign_in_unavailable` before any token is checked. The client id is not a secret; it is configuration (`settings`, env var). No client secret is needed for ID-token verification. |
| G5 | Linking. Look up `SocialAccount` by `(provider="google", uid=sub)`. If found, that account signs in. If not found: when a user with the same email (case-insensitive) exists, refuse with `google_account_not_linked` (`400`). No automatic link. Otherwise create the user with an unusable password and `is_verified=True`, and the link, in one `transaction.atomic()`. An `IntegrityError` from a race is treated as "not linked". |
| G6 | A linked account that is inactive is refused with `account_inactive` (`403`). This must be checked explicitly, because Django's `login()` does not check `is_active`. Revealing that the account is inactive to a caller who already presents a valid Google token for that address is acceptable. |
| G7 | Session. `start_session(request, user)` is extracted from `login_user` in `user/services.py` and used by both. It calls `login()` (session key cycled) and stores `login_at` (L5, L7). `ModelBackend` is the only backend, so `login()` needs no backend argument. |
| G8 | Audit. Every attempt writes one `AuditEvent`: `event_type="auth.google_sign_in"`, `outcome` `success` or `failure`, `user` (null on failure), `reason` (the error code only). Never the token, claims, or email in the row. The writer is `user.services.record_google_sign_in_event`, called from the view. |
| G9 | Throttle. `LoginRateThrottle` (`5/min` per IP, scope `login`, shared with password login). Guessing tokens and passwords share one budget. |
| G10 | Logging. The token and claims are never logged. The view logs nothing beyond the audit row. |
| G11 | The Google error messages are generic and do not echo the token or the claims. |
| G12 | The audit app has no append-only enforcement in this task. Guide 13 (append-only table, object lock, hash chain) is recorded as a follow-up. The audit model is the minimum needed for sign-in events. |

### Error codes

| Code | HTTP | Cause |
|---|---|---|
| `invalid_google_token` | 400 | Bad signature, wrong audience, wrong issuer, expired, or malformed |
| `google_email_not_verified` | 400 | `email_verified` is not `true` |
| `google_account_not_linked` | 400 | A password account already has this address, and no link exists |
| `account_inactive` | 403 | The linked account is deactivated (G6) |
| `google_sign_in_unavailable` | 503 | `GOOGLE_CLIENT_ID` is not configured (G4) |

Account enumeration note: `google_account_not_linked` tells a caller that the address has a password account. The caller must already hold a valid Google ID token for that address, so the disclosure is limited to someone who controls that Google account. This is recorded as an accepted risk, and the owner can decide otherwise.

## 3. Source check

### Sources consulted

| Source | What it says | Outcome |
|---|---|---|
| Context7 `/googleapis/google-auth-library-python` (google-auth, latest library docs) | `verify_oauth2_token(id_token, request, audience=None, clock_skew_in_seconds=0)` returns the decoded claims. Raises `GoogleAuthError` for an invalid issuer and `ValueError` when verification fails. The `sub` claim is the user id. The example uses `google.auth.transport.requests.Request`. The library has no standard-library transport. | **Adopted** for G2. **Raised as DEP-1:** the transport needs `requests` (or `urllib3`). |
| Context7 `/googleapis/google-auth-library-python` (urllib3 transport) | `google.auth.transport.urllib3.Request(http)` needs a `urllib3.PoolManager`. | Not a stdlib option. Recorded in DEP-1. |
| `amos-remote` AmosDrf, `amos-drf-auth-permissions.md` | Public actions use `AllowAny` set on the view. Email verification and password reset flows are plain service calls. Amos's example views use `TokenAuthentication`. | **Kept project decision:** session authentication (2.01), with `AllowAny` on the public sign-in view. |
| Amos production pack, guide 10 (`amos-production-guide-10-security-iam-secrets.md`) | No secrets in code or logs. OIDC and key rules for AWS. Auth for every route. Check the `azp` claim for browser tokens. | **Adopted:** no secret in code, `GOOGLE_CLIENT_ID` in configuration, and no token logged (G4, G10). The `azp` check is a Clerk rule and does not apply to Google ID tokens here. |
| Amos production pack, guide 13 (`amos-production-guide-13-auditing-activity-trails.md`) | An audit row per action, with actor, outcome and reason, and no raw secrets or message content. An append-only table with object lock. | **Adopted in part:** audit row per attempt with outcome and reason, and no token (G8). **Deferred:** append-only and hash chain (G12). |
| Amos DRF recommendations (`amos-drf-recommendations.md`) | Throttle authenticated writes. Anti-enumeration on flows. | **Adopted:** throttle (G9). Enumeration risk recorded above. |
| `backend/app/core/tests/test_app_structure.py` (project code) | `DOMAIN_APPS` includes `accounts` and `audit`. A domain app may not import another domain app. The audit-secret-words check runs once `audit/` exists. | **Kept:** the layout in STRUCT-1. The audit check is un-skipped automatically when `audit/` exists. No edit needed. `audit/models.py` must avoid the words token, password, secret and api_key, including in comments. |
| `backend/app/user/models.py` (project code) | `UserManager.create_user(email, password=None)` sets an unusable password. | **Reused** for Google-only accounts (G5). |
| `backend/app/user/services.py` (project code) | `login_user` calls `login()` and stores `login_at`. `AccountInactiveError` exists (2.07). | **Reused:** `start_session` is extracted (G7). |

## 4. Files

### 4.1 New: `backend/app/accounts/models.py` (full file)

```python
"""Models for the `accounts` app (Task 2.09). Holds sign-in provider links only."""

from django.conf import settings
from django.db import models


class SocialAccount(models.Model):
    """Links a sign-in provider subject to a user (G5).

    `uid` is the provider's subject identifier (Google `sub`). Each provider and
    subject pair links to at most one account.
    """

    PROVIDER_GOOGLE = "google"
    PROVIDER_CHOICES = [(PROVIDER_GOOGLE, "Google")]

    provider = models.CharField(max_length=32, choices=PROVIDER_CHOICES)
    uid = models.CharField(max_length=255)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="social_accounts",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["provider", "uid"],
                name="accounts_social_provider_uid_unique",
            ),
        ]

    def __str__(self):
        return f"{self.provider}:{self.uid}"
```

### 4.2 New: `backend/app/accounts/services.py` (full file)

```python
"""Google sign-in service (Task 2.09).

Verifies a Google ID token, links it to an account (G5), and starts a session
through user/services.py. Audit rows are written by the view through
user/services.py, not from this module (the structure test forbids domain apps
from importing each other).
"""

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from google.auth.exceptions import GoogleAuthError
from google.auth.transport.requests import Request as GoogleRequest
from google.oauth2 import id_token as google_id_token
from rest_framework import status

from accounts.models import SocialAccount
from core.exceptions import DomainError
from user.models import normalize_email
from user.services import AccountInactiveError, start_session

GOOGLE_PROVIDER = SocialAccount.PROVIDER_GOOGLE
GOOGLE_ISSUERS = {"accounts.google.com", "https://accounts.google.com"}


class GoogleSignInUnavailableError(DomainError):
    """Google sign-in is not configured on this deployment (G4). Maps to HTTP 503."""

    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    code = "google_sign_in_unavailable"

    def __init__(self):
        super().__init__("Google sign-in is not available.")


class InvalidGoogleTokenError(DomainError):
    """The Google ID token failed verification (G2, G3). Maps to HTTP 400."""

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
        super().__init__("This email address is registered with a password. Sign in with the password.")


def verify_google_id_token(token):
    """Return the verified claims of a Google ID token, or raise InvalidGoogleTokenError (G2, G3).

    The library checks the signature, the audience (the configured client id),
    and the expiry. It raises ValueError for those and GoogleAuthError for an
    invalid issuer. The issuer is checked again here (G3).
    """
    try:
        claims = google_id_token.verify_oauth2_token(
            token,
            GoogleRequest(),
            audience=settings.GOOGLE_CLIENT_ID,
        )
    except (ValueError, GoogleAuthError):
        raise InvalidGoogleTokenError() from None
    if claims.get("iss") not in GOOGLE_ISSUERS:
        raise InvalidGoogleTokenError()
    return claims


def _create_linked_user(email, subject):
    """Create a verified, passwordless account and its link, or refuse if the address is taken (G5)."""
    user_model = get_user_model()
    if user_model.objects.filter(email__iexact=email).exists():
        raise GoogleAccountNotLinkedError()
    try:
        with transaction.atomic():
            user = user_model.objects.create_user(email=email, password=None, is_verified=True)
            SocialAccount.objects.create(provider=GOOGLE_PROVIDER, uid=subject, user=user)
    except IntegrityError:
        raise GoogleAccountNotLinkedError() from None
    return user


def sign_in_with_google(request, *, id_token):
    """Sign in with a Google ID token, linking or creating the account (G1 to G7).

    The order: configuration, verification (G2, G3), email_verified (G3), the link
    (G5), the active check (G6), and the session (G7).
    """
    if not settings.GOOGLE_CLIENT_ID:
        raise GoogleSignInUnavailableError()
    claims = verify_google_id_token(id_token)
    if claims.get("email_verified") is not True:
        raise GoogleEmailNotVerifiedError()
    subject = str(claims["sub"])
    email = normalize_email(claims["email"])
    link = SocialAccount.objects.select_related("user").filter(provider=GOOGLE_PROVIDER, uid=subject).first()
    user = link.user if link is not None else _create_linked_user(email, subject)
    if not user.is_active:
        raise AccountInactiveError()
    start_session(request, user)
    return user
```

### 4.3 New: `backend/app/accounts/serializers.py` (full file)

```python
"""Serializers for the `accounts` app (Task 2.09). Validate input only."""

from rest_framework import serializers


class GoogleSignInSerializer(serializers.Serializer):
    """Input for Google sign-in (G1). The service checks the token."""

    id_token = serializers.CharField(max_length=4096, trim_whitespace=True)
```

### 4.4 New: `backend/app/accounts/views.py` (full file)

```python
"""Views for the `accounts` app (Task 2.09)."""

from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect
from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.serializers import GoogleSignInSerializer
from accounts.services import sign_in_with_google
from core.exceptions import DomainError
from user.serializers import AccountSerializer
from user.services import GOOGLE_SIGN_IN_FAILURE, GOOGLE_SIGN_IN_SUCCESS, record_google_sign_in_event
from user.throttles import LoginRateThrottle


class GoogleSignInView(APIView):
    """Sign in with a Google ID token (G1, G9). Anonymous. Every attempt is audited (G8)."""

    authentication_classes = [SessionAuthentication]
    permission_classes = [AllowAny]
    # Shares the login budget: token and password guesses count together (G9).
    throttle_classes = [LoginRateThrottle]
    throttle_scope = "login"
    http_method_names = ["post", "head", "options"]

    @method_decorator(csrf_protect)
    def post(self, request):
        """Verify the token, sign the account in, and audit the attempt."""
        serializer = GoogleSignInSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            user = sign_in_with_google(request, id_token=serializer.validated_data["id_token"])
        except DomainError as exc:
            record_google_sign_in_event(outcome=GOOGLE_SIGN_IN_FAILURE, reason=exc.code)
            raise
        record_google_sign_in_event(outcome=GOOGLE_SIGN_IN_SUCCESS, user=user)
        return Response(AccountSerializer(user).data, status=status.HTTP_200_OK)
```

### 4.5 New: `backend/app/accounts/urls.py` (full file)

```python
"""URL routes for the `accounts` app (Task 2.09). Mounted under `api/v1/` in app_settings/urls.py."""

from django.urls import path

from accounts.views import GoogleSignInView

urlpatterns = [
    path("auth/google/", GoogleSignInView.as_view(), name="auth-google"),
]
```

### 4.6 New: `backend/app/audit/models.py` (full file)

```python
"""Audit records (Task 2.09). Sign-in events for now.

Each row holds identifiers, an outcome and a short code only. Append-only
enforcement is a follow-up task (guide 13).
"""

from django.conf import settings
from django.db import models


class AuditEvent(models.Model):
    """One audited event. `reason` holds a short error code, never a credential or message body."""

    OUTCOME_SUCCESS = "success"
    OUTCOME_FAILURE = "failure"
    OUTCOME_CHOICES = [
        (OUTCOME_SUCCESS, "Success"),
        (OUTCOME_FAILURE, "Failure"),
    ]

    occurred_at = models.DateTimeField(auto_now_add=True)
    event_type = models.CharField(max_length=64)
    outcome = models.CharField(max_length=16, choices=OUTCOME_CHOICES)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="audit_events",
    )
    reason = models.CharField(max_length=64, blank=True)

    class Meta:
        indexes = [models.Index(fields=["event_type", "occurred_at"])]
        ordering = ["-occurred_at"]
```

### 4.7 New: `backend/app/audit/services.py` (full file)

```python
"""Audit writer (Task 2.09). Callers pass ids and codes only."""

from audit.models import AuditEvent


def record_event(*, event_type, outcome, user=None, reason=""):
    """Write one audit row and return it. The caller never passes a credential or message body."""
    return AuditEvent.objects.create(
        event_type=event_type,
        outcome=outcome,
        user=user,
        reason=reason,
    )
```

### 4.8 Changed: `backend/app/user/services.py` (full file)

Changes against the 2.07 version: imports for `AuditEvent` and `record_event`; `start_session` extracted from `login_user` (G7); `GOOGLE_SIGN_IN_EVENT`, `GOOGLE_SIGN_IN_SUCCESS`, `GOOGLE_SIGN_IN_FAILURE` and `record_google_sign_in_event` added (G8). Every other function is unchanged.

```python
"""User services (Tasks 2.02 to 2.09).

Business rules for registration, sign-in, sign-out, password change, password
reset, email verification, account lifecycle, and the shared session start used
by Google sign-in. Views pass validated input only. Email copy is in user/emails.py.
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
```

Check on section 4.8: the `AuditEvent` import is used for the outcome constants, and `record_event` is used by `record_google_sign_in_event`. Both imports are in `user`, which is not a domain app, so the structure test allows them.

### 4.9 Changed: `backend/app/app_settings/urls.py` (exact edit)

Owner applies one line. The file is not reproduced here because the change is one `include`, and the rest of the file is unchanged. Add beside the existing `user.urls` include:

```python
path("api/v1/", include("accounts.urls")),
```

Route name `auth-google` is unique. The accounts URL module holds only this route.

### 4.10 Changed: `backend/app/app_settings/settings/base.py` (exact edits)

Owner applies these:

1. In `INSTALLED_APPS`, add `"accounts"` and `"audit"`.
2. Beside `FRONTEND_URL` (line 49), add:

```python
GOOGLE_CLIENT_ID = env_str("GOOGLE_CLIENT_ID", "")  # OAuth client id; configuration, not a secret (G4)
```

Production must set `GOOGLE_CLIENT_ID`. Without it the endpoint returns `503`. No client secret is needed. `requirements/base.txt` gains `google-auth` and `requests`, if DEP-1 is approved.

### 4.11 Migrations (proposed, not generated)

Per CLAUDE.md section 4 item 10, no migration is generated here. The owner runs `makemigrations accounts audit` after incorporating the models, and reviews the output against this description.

| Migration | Operations | Rollback |
|---|---|---|
| `accounts.0001_initial` | `CreateModel SocialAccount` (provider, uid, user FK, created_at), `UniqueConstraint accounts_social_provider_uid_unique` on (provider, uid) | `migrate accounts zero` drops the table |
| `audit.0001_initial` | `CreateModel AuditEvent` (occurred_at, event_type, outcome, user FK nullable, reason), index on (event_type, occurred_at) | `migrate audit zero` drops the table |

Neither migration changes the `user` table. `User.is_verified` already exists (2.06).

## 5. Database and security impact

- **Database:** two new tables. No change to existing tables. Rollback drops the new tables only.
- **Accounts:** a Google-created account has an unusable password and `is_verified=True`. The owner should know that a password reset cannot be used on such an account until a password is set. The reset request for such an account sends a link and the reset works, because `set_password` is valid for an unusable hash. This is the Django behaviour and is recorded here as a consequence.
- **Linking:** no link by email (G5). A password account can be taken over only by its owner.
- **Tokens:** never stored, logged or audited (G8, G10).
- **Throttle:** shared login budget per IP (G9).
- **CSRF:** enforced on the POST (G1).
- **Session:** `login()` cycles the session key and `login_at` is set (G7).
- **Inactive accounts:** refused before the session starts (G6).
- **Dependencies:** `google-auth` and `requests`, pending DEP-1.
- **Open risks, recorded:** the enumeration disclosure in section 2 (accepted, owner may decide otherwise); no append-only audit yet (G12); the verifier needs network access to Google's certificates, which the library fetches and caches.

## 6. Test mapping

File: `backend/app/accounts/tests/test_google_sign_in.py`. Command: `.\scripts\run-backend-tests.ps1 accounts/tests/test_google_sign_in.py --no-cov` (from the repo root).

Red result: **19 collected, 19 failed.** Each failure is a missing route (`404`), a missing app, or a missing setting, as expected at this stage.

| Test | Covers |
|---|---|
| `test_valid_token_for_a_new_address_creates_a_verified_account` | G3, G5 |
| `test_valid_token_creates_a_session_cookie` | G7 |
| `test_valid_token_for_a_linked_account_signs_that_account_in` | G5 |
| `test_the_verifier_is_called_with_the_configured_client_id` | G2, G4 |
| `test_wrong_audience_is_refused` | G2 |
| `test_wrong_issuer_is_refused` | G3 |
| `test_expired_token_is_refused` | G2 |
| `test_unverified_google_email_is_refused` | G3 |
| `test_forged_or_altered_token_is_refused` | G2 |
| `test_existing_password_account_is_not_linked_by_email` | G5 |
| `test_deactivated_linked_account_is_refused` | G6 |
| `test_a_google_subject_links_to_one_account_only` | G5 |
| `test_sign_in_records_an_audit_event_without_the_token` | G8, G10 |
| `test_failed_sign_in_records_an_audit_event` | G8 |
| `test_google_sign_in_does_not_send_a_verification_email` | G3 |
| `test_sign_in_is_refused_without_a_csrf_token` | G1 |
| `test_sign_in_is_throttled_per_ip` | G9 |
| `test_get_is_not_allowed` | G1 |
| `test_sign_in_is_unavailable_when_the_client_id_is_not_configured` | G4 |

Also affected, not new tests:
- `core/tests/test_app_structure.py::test_audit_app_has_no_secret_fields` runs once `audit/` exists. It is no longer skipped. It must pass with section 4.6.
- `core/tests/test_app_structure.py::test_no_domain_app_imports_another_domain_apps_models` must pass with section 4.4a, which imports only `user`, and with section 4.7.

## 7. Test-support change (already applied)

To let `accounts` tests use the shared client fixtures, `api`, `csrf_api` and the throttle-cache reset moved from `user/tests/conftest.py` to a new root `backend/app/conftest.py`. `user/tests/conftest.py` keeps only the `user` fixture. This is test infrastructure, not application code. After this change the `user` and `accounts` test folders together show 258 passed and the 19 red 2.09 tests failing, as expected.

## 8. Owner incorporation steps (after approval)

1. Approve or change DEP-1 and STRUCT-1.
2. Add the dependencies to `requirements/base.txt` (section 5).
3. Incorporate sections 4.1 to 4.8 (new files and the `user/services.py` change).
4. Apply section 4.9 and 4.10 (`app_settings/urls.py` and `base.py`).
5. Run `python manage.py makemigrations accounts audit` and review against section 4.11.
6. Run `.\scripts\run-backend-tests.ps1 accounts/tests/test_google_sign_in.py --no-cov`. Expected: 19 passed.
7. Run the full suite `.\scripts\run-backend-tests.ps1`. Expected: all pass, coverage 100%.
8. Run `uvx ruff@0.17.6 check .` and `uvx ruff@0.17.6 format --check` from `backend/app/`.

## 9. Sources consulted (summary)

Context7 for google-auth (verifier signature, issuer errors, transports). Amos DRF auth pack. Amos production pack, guides 10 and 13. The project's own `test_app_structure.py`, `user/models.py`, `user/services.py`, `user/views.py`, `base.py` (`INSTALLED_APPS`, `FRONTEND_URL`) and `core/tests/test_app_structure.py`. The Amos production pack has no Google-specific guide. Its guidance on secrets and audit trails is applied in sections 2 and 5.

## 10. Implementation record

Applied on task/2.09-google-sign-in, stacked on the 2.08 commit.

**Approved adjustments (all applied in accounts/services.py):**
1. claims.get("sub") and claims.get("email") are checked; a missing or empty value raises invalid_google_token.
2. google.auth.exceptions.TransportError is caught before GoogleAuthError. It is logged by exception type only, so the token never reaches the log, and it raises google_sign_in_unavailable (503).
3. In _create_linked_user, the IntegrityError path first looks up the link. If another request created it, the existing user is returned. Otherwise google_account_not_linked is raised.

**Also applied:** apps.py and __init__.py for accounts and audit, and accounts/tests/__init__.py was removed with the moved tests (below). google-auth==2.63.1 (uploaded 2026-11-21, 16 days old at pin) and requests==2.34.2 (uploaded 2026-05-14) were added to requirements/base.txt. Both pins are at least two weeks old, as CLAUDE.md requires.

**Deviations from the approved text, and why:**
- **Test file location.** The sign-in tests moved from accounts/tests/ to user/tests/test_google_sign_in.py. A test in accounts importing audit breaks test_no_domain_app_imports_another_domain_apps_models. user may import both.
- **Mock layer.** The first red tests mocked the wrapper verify_google_id_token. That bypassed the error mapping, so the view returned 500. The tests now mock the library call, google.oauth2.id_token.verify_oauth2_token. The test count rose from 19 to 23 (the three adjustments and the concurrent-link case).
- **Architecture guards updated for Phase 2 (STRUCT-1).** core/tests/test_app_structure.py now lists accounts and audit in INSTALLED_PROJECT_APPS. core/tests/test_project_bootstrap.py::test_no_business_app_is_registered_in_phase_1 no longer lists accounts and audit. Both apps are the approved Phase 2 apps. The audit structure check now runs, instead of being skipped.
- **AuditEvent.__str__** was added for the project's model lint rule (DJ008).

**Verification:**
- 2.09 tests: user/tests/test_google_sign_in.py, 23 passed.
- Full suite: 469 passed, 0 skipped, coverage 100%.
- ruff check . passes. ruff format --check passes for every file this task touches. Seven files outside this change are still flagged (app_settings/settings/dev.py, prod.py, core/email.py, user/emails.py, user/migrations/0002_user_is_verified.py, user/models.py, user/throttles.py).

**Migrations (owner step, section 4.11):** not generated. Run python manage.py makemigrations accounts audit, then review the output against section 4.11. The test database currently creates the two tables without migrations files.

**Settings to set in production:** GOOGLE_CLIENT_ID. Without it the endpoint returns 503.

AWAITING PROJECT-OWNER APPROVAL — DO NOT IMPLEMENT DIRECTLY IN IDE.