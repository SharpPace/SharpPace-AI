# Task 2.05 — Password management: proposal

Phase 2 (Identity and authentication), roadmap Task 2.05. Status: **red tests written, awaiting project-owner approval.** No backend application code has been changed. The owner incorporates the code in section 5.

Scope from `PHASE-02.md`: password change, password reset request, secure reset token, token expiry, token reuse prevention, password validation.

Approved records this proposal builds on: `docs/engineering/phases/phase-02-identity-and-authentication/phase-02-spec.md` (Tasks 2.01 to 2.04). Decisions carried forward: R1 response shape, R2 `403` for unauthenticated, D2 / L6 / K5 CSRF on anonymous POSTs, L4 throttles per IP and per process, 2.01 session settings (`SESSION_ABSOLUTE_AGE`, idle timeout).

---

## 1. Source check (CLAUDE.md section 8a)

### 1.1 Sources consulted

| Source | What it says | Used how |
|---|---|---|
| `amos-remote` `list_doc_sources` and `AmosDrf` `llms.txt` | Index of the DRF pack. Routes auth, email, service, test and recommendation files | Selected the files below |
| `AmosDrf` `amos-drf-workflow-tdd.md` | Plan, then red tests, then code. Stop on errors. Recommendations are proposals only | Followed. This proposal is the plan and the review block (section 6) |
| `AmosDrf` `amos-drf-auth-permissions.md` | Protected views declare `authentication_classes` and `permission_classes`. Public actions use `AllowAny`. Password reset is named as an auth flow | Adopted: each view declares both. Password change uses `IsAuthenticated`; reset endpoints use `AllowAny` |
| `AmosDrf` `amos-drf-test-matrix.md` | Anti-enumeration: unknown email gives the same response as a known one. Throttled endpoints assert `429`. Auth flows: reset blacklists old sessions. Edge cases: unicode, boundaries | Adopted in `test_password_change.py` and `test_password_reset.py` |
| `AmosDrf` `amos-drf-email-notifications.md` | `FRONTEND_URL` for links, never a hardcoded host. Email from a Celery task (`.delay`), never the request thread. Reset codes expire in 10 minutes. Mock the send in tests | `FRONTEND_URL` adopted. Celery **not** adopted now (section 1.3, open decision O1). Reset lifetime **differs** from Amos (open decision O2) |
| `AmosDrf` `amos-drf-service-pattern.md` | Business logic in `services.py`. Views thin. Services raise, views map | Adopted: `change_password`, `request_password_reset`, `user_for_reset_link`, `complete_password_reset` in `user/services.py` |
| `AmosDrf` `amos-drf-recommendations.md` | Anti-enumeration on reset (adopted). Per-email attempt counter (not adopted now, see section 9). Celery payloads must not carry codes (not applicable: the send is synchronous) | Raised as recommendations only (section 9) |
| Context7 `/websites/djangoproject_en` (Django 5.2) | `validate_password(password, user=None)` raises `ValidationError` with all messages. `update_session_auth_hash(request, user)` keeps the current session and rotates the key. `PASSWORD_RESET_TIMEOUT` default 3 days | Adopted. Default timeout changed on purpose (P5) |
| Context7 `/websites/djangoproject_en` (Django 5.2), send_mail | `send_mail(subject, message, from_email, recipient_list)`. `from_email=None` uses `DEFAULT_FROM_EMAIL`. Newlines in headers raise `BadHeaderError` | Adopted. `DEFAULT_FROM_EMAIL` added to settings. `EmailField` on the request blocks header injection before the send |
| Django 5.2.20 source (`.venv`, `django/contrib/auth/tokens.py`) | `PasswordResetTokenGenerator` hashes `user.pk`, `user.password`, `last_login`, the timestamp and the email. `_now()` is the test hook for expiry | Adopted: `default_token_generator`. Expiry tested by patching `_now` |
| Context7 `/encode/django-rest-framework` (3.18.3) `ScopedRateThrottle` | Key = scope plus user id (authenticated) or IP (anonymous). Rates from `DEFAULT_THROTTLE_RATES` | Adopted for `password_change`. IP-keyed variant for reset endpoints, reusing the L4 pattern |
| Project code: `user/services.py`, `user/views.py`, `user/serializers.py`, `user/throttles.py`, `app_settings/settings/base.py`, `core/exceptions.py` | Existing patterns: `DomainError` subclasses map to `{"detail", "code"}`. `AUTH_PASSWORD_VALIDATORS` already set. `LoginRateThrottle` keyed by IP. `csrf_protect` on anonymous POSTs | Reused. No parallel mechanism added |
| `docs/engineering/Master-Development-Roadmap.md` | Background jobs (Celery) are in the approved stack. Celery is Task 11.03 (Redis and Celery integration) | Basis for open decision O1 |
| `requirements/base.txt` | Django 5.2.20, DRF 3.18.3, drf-spectacular 0.30.0. No Celery, no new mail package | Confirms no dependency is needed |

### 1.2 Amos recommendations, decided

| Recommendation | Decision |
|---|---|
| Anti-enumeration on reset (`amos-drf-recommendations.md`, Safer by default) | **Adopted** (P4). Same `202`, same body, no email for unknown or deactivated accounts |
| Per-email attempt counter | **Not adopted now.** Per-IP throttle only, as for login (L4). Per-account throttling is recorded as a follow-up in section 9 |
| Reset codes expire in 10 minutes (`amos-drf-email-notifications.md`) | **Differs.** Proposed 1 hour (P5, open decision O2). Amos's 10 minutes is for a 6-digit code, which can be guessed. Django's token is a long HMAC, so a shorter window adds little security and more friction |
| Email from a Celery task, `.delay` (`amos-drf-email-notifications.md`) | **Not adopted now.** Synchronous send, because Celery is roadmap Task 11.03 and adding it here needs owner approval (O1) |
| `FRONTEND_URL` for links | **Adopted** |
| Mock email in tests | **Adopted.** `EMAIL_BACKEND` is `locmem` in `test.py`, so the outbox is real and asserted |

### 1.3 Conflicts raised to the owner

1. **Email timing and Celery (O1).** Amos says never send email from the request thread. The approved stack has Celery, but the roadmap schedules it for Task 11.03. A synchronous send makes a known-email reset take longer than an unknown-email one. That timing difference could reveal whether an account exists. The response body is identical, so the leak is timing only. Options are in section 8.
2. **Reset lifetime (O2).** One hour is proposed. Amos uses 10 minutes.

No approved project decision is overridden silently. Both conflicts are listed for the owner.

---

## 2. Decisions (P1 to P9)

| ID | Decision |
|---|---|
| P1 | `POST /api/auth/password/change/` (name `auth-password-change`). Requires a session. Body `current_password`, `new_password`. Returns `204` with no body. A wrong current password returns `400` with `{"detail": "Current password is incorrect.", "code": "invalid_current_password"}` and the password is unchanged. `update_session_auth_hash` keeps the current session and invalidates the others. |
| P2 | New passwords use `AUTH_PASSWORD_VALIDATORS` (existing: similarity to the account, minimum length, common passwords, numeric-only). The same check runs for registration, change and reset, through one helper `check_password_rules`. Failures return `400` with `{"new_password": [...]}` (or `{"password": [...]}` for registration, unchanged). |
| P3 | Throttles, all `5/min` (`DEFAULT_THROTTLE_RATES`): `password_change` per user id (authenticated), `password_reset` per IP, `password_reset_confirm` per IP. The IP-keyed behaviour is shared with login through `IpScopedRateThrottle`, so `LoginRateThrottle` keeps its L4 behaviour. |
| P4 | `POST /api/auth/password/reset/` (name `auth-password-reset`). Anonymous, `AllowAny`. Body `email`. Returns `202` with no body for every well-formed email. An email is sent only to an active account. Unknown and deactivated accounts get the same `202` and no email. |
| P5 | Token: Django's `default_token_generator`. It is bound to the password hash, so it stops working after any password change. Lifetime `PASSWORD_RESET_TIMEOUT = 3600` (one hour). **Open decision O2.** |
| P6 | A reset does not sign the user in. Sign-in is a separate step, as for registration (D6). |
| P7 | After a reset, every session of that user is invalid. Django's session auth hash changes with the password, so an old session fails the next request. |
| P8 | `POST /api/auth/password/reset/confirm/` (name `auth-password-reset-confirm`). Anonymous, `AllowAny`. Body `uid`, `token`, `new_password`. Returns `204` with no body. The `uid` is the URL-safe base64 of the account's `public_id`, not its database pk. Every invalid link (bad base64, unknown account, deactivated account, bad or expired token, token already used, token from before a password change) returns the same `400` with `{"detail": "This password reset link is invalid or has expired.", "code": "invalid_reset_link"}`. A weak new password returns `400` with `{"new_password": [...]}`, and the token stays usable. |
| P9 | `csrf_protect` on the anonymous reset request and confirm, the same rule as login (L6), registration (D2) and logout (K5). The SPA must hold a CSRF cookie first. The endpoint that issues that cookie belongs to Task 2.08 or 10.03 (existing open item). |

Reset email (plain text, subject `Reset your SharpPace password`), link format:

```
{FRONTEND_URL}/reset-password?uid={uid}&token={token}
```

The email never contains the password or its hash.

---

## 3. Design

| Layer | Change |
|---|---|
| Settings (`app_settings/settings/base.py`) | Add `FRONTEND_URL`, `DEFAULT_FROM_EMAIL`, `PASSWORD_RESET_TIMEOUT`. Add three throttle rates. Full file in section 5.7 |
| Model | None. No migration |
| Service (`user/services.py`) | Add `change_password`, `request_password_reset`, `user_for_reset_link`, `complete_password_reset`, and the two errors `InvalidCurrentPasswordError`, `InvalidResetLinkError`. Existing functions unchanged |
| Serializers (`user/serializers.py`) | Add `check_password_rules`, `PasswordChangeSerializer`, `PasswordResetRequestSerializer`, `PasswordResetConfirmSerializer`. `RegisterSerializer.validate` uses `check_password_rules` (same rules, same error shape) |
| Throttles (`user/throttles.py`) | Add `IpScopedRateThrottle` (the L4 key logic). `LoginRateThrottle` becomes a subclass with no behaviour change |
| Views (`user/views.py`) | Add `PasswordChangeView`, `PasswordResetRequestView`, `PasswordResetConfirmView`. Thin: validate, call service, map response |
| URLs (`app_settings/urls.py`) | Add three routes |
| Tests (`user/tests/`) | `test_password_change.py` (12 functions, 14 cases), `test_password_reset.py` (29 functions, 34 cases), `helpers.py` (shared constants, `authenticated_session`, `probe`, `password_is`, `reset_link_params`, `inactive_user`), `test_logout.py` (refactored to the shared helpers; assertions unchanged) |

**Reuse (CLAUDE.md 5a).** One password rule helper for three endpoints. One IP throttle class for login and both reset endpoints. One session helper for tests. One probe helper. Nothing is duplicated.

**Dependencies.** None added. Django built-ins (`default_token_generator`, `send_mail`, `update_session_auth_hash`, `validate_password`) and DRF built-ins (`ScopedRateThrottle`, `IsAuthenticated`).

**Database impact.** None. No schema change. Password updates go to the existing `password` column. Other sessions are invalidated by the hash check, and their `django_session` rows remain until they expire or `clearsessions` runs.

**Security impact.**
- Password change needs a session, CSRF and the current password. Other sessions end.
- Reset is anonymous but: no account enumeration in the response; links are single-use and tied to the password hash; expiry is one hour; the link carries the public id, not the pk; deactivated accounts get no email and cannot use a link; all sessions end on reset.
- Throttles on all three endpoints.
- CSRF on the anonymous endpoints.
- No secret or password in the email, logs or response.
- Known gap: timing (O1). Per-account throttling is not added (section 9).

**Rollback.** Revert the files in section 5 and the settings. No migration to reverse. Passwords already changed stay changed.

---

## 4. Test plan

Red tests are in the working tree. Run: `scripts/run-backend-tests.ps1 user/tests/test_password_change.py user/tests/test_password_reset.py user/tests/test_logout.py`.

**Red result (before incorporation):** 48 failed, 17 passed (the 17 are the existing logout tests, which still pass, and are shown as a control). Full suite: 48 failed, 299 passed, 1 skipped (the 299 is the existing baseline). Every failure is one of: `404` on a missing route, `405` expected but `404` returned, `ImportError` on a missing service, `AttributeError` or wrong value on a missing setting (`FRONTEND_URL`, `PASSWORD_RESET_TIMEOUT`). No fixture or environment error. Ruff check and format pass on `user/tests/`.

Ruff on the backend tree: `python -m ruff check .` and `python -m ruff format --check .` must be run after incorporation.

---

## 5. Files in full

Paths are relative to the repo root. Files are complete. Nothing is elided.

### 5.1 `backend/app/user/services.py`

```python
"""User services (Tasks 2.02 to 2.05).

Business rules for registration, sign-in, sign-out, password change and password
reset. Views pass validated input only.
"""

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
from django.core.mail import send_mail
from django.utils import timezone
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from rest_framework import status

from core.exceptions import DomainError
from user.models import normalize_email

SESSION_LOGIN_AT_KEY = "login_at"

PASSWORD_RESET_SUBJECT = "Reset your SharpPace password"
PASSWORD_RESET_MESSAGE = (
    "We received a request to reset your SharpPace password.\n\n"
    "Open this link to choose a new password. It can be used once and expires in one hour:\n"
    "{link}\n\n"
    "If you did not ask for this, ignore this email. Your password has not changed."
)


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
    """Email a reset link to an active account (P4).

    For an unknown or deactivated email this does nothing. The caller answers
    202 in every case, so the response never reveals whether the account exists.
    """
    user = get_user_model().objects.filter(email=normalize_email(email), is_active=True).first()
    if user is None:
        return
    uid = urlsafe_base64_encode(force_bytes(user.public_id))
    token = default_token_generator.make_token(user)
    link = f"{settings.FRONTEND_URL}/reset-password?uid={uid}&token={token}"
    send_mail(
        subject=PASSWORD_RESET_SUBJECT,
        message=PASSWORD_RESET_MESSAGE.format(link=link),
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[user.email],
    )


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
```

### 5.2 `backend/app/user/serializers.py`

```python
"""Serializers for the `user` app (Tasks 2.02 to 2.05).

Validate input and shape output. Business rules live in user/services.py.
"""

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from user.models import normalize_email
from user.services import user_for_reset_link


def _password_field():
    return serializers.CharField(
        write_only=True,
        trim_whitespace=False,
        style={"input_type": "password"},
    )


def check_password_rules(password, user, field):
    """Run AUTH_PASSWORD_VALIDATORS and raise a DRF field error under `field` (P2).

    Shared by registration, password change and reset confirmation, so all three
    apply the same rules.
    """
    try:
        validate_password(password, user=user)
    except DjangoValidationError as exc:
        raise serializers.ValidationError({field: list(exc.messages)}) from exc


class AccountSerializer(serializers.Serializer):
    """Output shape for an account. Used by registration and login."""

    email = serializers.EmailField(max_length=254)
    public_id = serializers.UUIDField(read_only=True)


class RegisterSerializer(AccountSerializer):
    password = _password_field()

    def validate_email(self, value):
        normalized = normalize_email(value)
        if get_user_model().objects.filter(email=normalized).exists():
            raise serializers.ValidationError("A user with this email already exists.")
        return normalized

    def validate(self, attrs):
        candidate = get_user_model()(email=attrs["email"])
        check_password_rules(attrs["password"], candidate, "password")
        return attrs


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=254)
    password = _password_field()


class PasswordChangeSerializer(serializers.Serializer):
    current_password = _password_field()
    new_password = _password_field()

    def validate(self, attrs):
        check_password_rules(attrs["new_password"], self.context["request"].user, "new_password")
        return attrs


class PasswordResetRequestSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=254)


class PasswordResetConfirmSerializer(serializers.Serializer):
    uid = serializers.CharField(max_length=128)
    token = serializers.CharField(max_length=256)
    new_password = _password_field()

    def validate(self, attrs):
        # Raises InvalidResetLinkError for any invalid link, before the password is checked.
        user = user_for_reset_link(uid=attrs["uid"], token=attrs["token"])
        check_password_rules(attrs["new_password"], user, "new_password")
        attrs["user"] = user
        return attrs
```

### 5.3 `backend/app/user/throttles.py`

```python
"""Throttles for the `user` app (Tasks 2.03 to 2.05).

Decisions L4 (login) and P3 (password endpoints): counts are per IP address,
on every request, whether or not the caller has a session.
"""

from rest_framework.throttling import ScopedRateThrottle


class IpScopedRateThrottle(ScopedRateThrottle):
    """Key requests by IP only.

    ScopedRateThrottle keys anonymous requests by IP and authenticated requests
    by user id. For login and the anonymous reset endpoints, a successful request
    would then reset the budget, so the key is always the IP here.
    """

    def get_cache_key(self, request, view):
        return self.cache_format % {
            "scope": self.scope,
            "ident": self.get_ident(request),
        }


class LoginRateThrottle(IpScopedRateThrottle):
    """Login attempts from one IP (L4). Uses the `login` scope."""
```

### 5.4 `backend/app/user/views.py`

```python
"""User views (Tasks 2.02 to 2.05).

Public endpoints use session authentication (Task 2.01). Throttles follow L4 (login)
and P3 (password endpoints).
"""

from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect
from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from user.serializers import (
    AccountSerializer,
    LoginSerializer,
    PasswordChangeSerializer,
    PasswordResetConfirmSerializer,
    PasswordResetRequestSerializer,
    RegisterSerializer,
)
from user.services import (
    change_password,
    complete_password_reset,
    login_user,
    logout_user,
    register_user,
    request_password_reset,
)
from user.throttles import IpScopedRateThrottle, LoginRateThrottle


class RegisterView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [AllowAny]

    @method_decorator(csrf_protect)
    def post(self, request):
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = register_user(
            email=serializer.validated_data["email"],
            password=serializer.validated_data["password"],
        )
        return Response(AccountSerializer(user).data, status=status.HTTP_201_CREATED)


class LoginView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [AllowAny]
    # Keyed by IP on every request, so successful logins cannot reset the budget.
    throttle_classes = [LoginRateThrottle]
    throttle_scope = "login"

    @method_decorator(csrf_protect)
    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = login_user(
            request,
            email=serializer.validated_data["email"],
            password=serializer.validated_data["password"],
        )
        return Response(AccountSerializer(user).data, status=status.HTTP_200_OK)


class LogoutView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [AllowAny]

    # Decision K5: csrf_protect also covers anonymous requests, so a third-party
    # page cannot sign the user out. Authenticated requests are checked by DRF.
    @method_decorator(csrf_protect)
    def post(self, request):
        logout_user(request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class PasswordChangeView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated]
    # Authenticated requests are keyed by user id, so the limit applies per account (P3).
    # SessionAuthentication enforces CSRF for this endpoint (authenticated POST).
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "password_change"

    def post(self, request):
        serializer = PasswordChangeSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        change_password(
            request,
            current_password=serializer.validated_data["current_password"],
            new_password=serializer.validated_data["new_password"],
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class PasswordResetRequestView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [AllowAny]
    throttle_classes = [IpScopedRateThrottle]
    throttle_scope = "password_reset"

    @method_decorator(csrf_protect)
    def post(self, request):
        serializer = PasswordResetRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        # Same 202 whether or not the account exists (P4).
        request_password_reset(email=serializer.validated_data["email"])
        return Response(status=status.HTTP_202_ACCEPTED)


class PasswordResetConfirmView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [AllowAny]
    throttle_classes = [IpScopedRateThrottle]
    throttle_scope = "password_reset_confirm"

    @method_decorator(csrf_protect)
    def post(self, request):
        serializer = PasswordResetConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        complete_password_reset(
            serializer.validated_data["user"],
            new_password=serializer.validated_data["new_password"],
        )
        return Response(status=status.HTTP_204_NO_CONTENT)
```

### 5.5 `backend/app/app_settings/urls.py`

```python
"""Root URL configuration."""

from django.conf import settings
from django.urls import path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from core.views import db_health, health
from user.views import (
    LoginView,
    LogoutView,
    PasswordChangeView,
    PasswordResetConfirmView,
    PasswordResetRequestView,
    RegisterView,
)

urlpatterns = [
    path("health/", health, name="health"),
    path("health/db/", db_health, name="health-db"),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/auth/register/", RegisterView.as_view(), name="auth-register"),
    path("api/auth/login/", LoginView.as_view(), name="auth-login"),
    path("api/auth/logout/", LogoutView.as_view(), name="auth-logout"),
    path("api/auth/password/change/", PasswordChangeView.as_view(), name="auth-password-change"),
    path(
        "api/auth/password/reset/",
        PasswordResetRequestView.as_view(),
        name="auth-password-reset",
    ),
    path(
        "api/auth/password/reset/confirm/",
        PasswordResetConfirmView.as_view(),
        name="auth-password-reset-confirm",
    ),
]

if settings.SWAGGER_ENABLED:
    urlpatterns += [
        path(
            "api/schema/swagger-ui/",
            SpectacularSwaggerView.as_view(url_name="schema"),
            name="swagger-ui",
        ),
    ]
```

### 5.6 `backend/app/user/tests/` (already in the working tree)

Test files are already written and are not reproduced here. Their full test list is in section 6.

### 5.7 `backend/app/app_settings/settings/base.py`

Owner applies this file. Only the session block gains three settings after `SESSION_ABSOLUTE_AGE`, and the throttle rates gain three entries. All other lines are unchanged.

```python
"""Base settings shared by every environment.

Holds no secrets and no environment-specific flags. Environment modules
(dev, test, prod) import this module and override only what they need.
"""

import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

from app_settings.settings.database import database_settings

BASE_DIR = Path(__file__).resolve().parents[2]  # backend/app


def env_str(name, default=None):
    value = os.environ.get(name, default)
    if value is None:
        raise ImproperlyConfigured(f"Required environment variable {name} is not set.")
    return value


def env_bool(name, default=False):
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def env_list(name, default=""):
    return [item.strip() for item in os.environ.get(name, default).split(",") if item.strip()]


SECRET_KEY = env_str("DJANGO_SECRET_KEY")
DEBUG = False
ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS")
SWAGGER_ENABLED = False
SESSION_ENGINE = "django.contrib.sessions.backends.db"
SESSION_COOKIE_AGE = 60 * 30  # idle timeout: 30 minutes
SESSION_SAVE_EVERY_REQUEST = True  # each request renews the idle window
SESSION_EXPIRE_AT_BROWSER_CLOSE = False
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_HTTPONLY = False
SESSION_ABSOLUTE_AGE = 60 * 60 * 24 * 14  # 14 days from login; enforced by user.middleware

# Task 2.05 password reset
FRONTEND_URL = env_str("FRONTEND_URL", "http://localhost:5173")  # reset links point here (O3)
DEFAULT_FROM_EMAIL = env_str("DJANGO_DEFAULT_FROM_EMAIL", "no-reply@localhost")  # set in production (O3)
PASSWORD_RESET_TIMEOUT = 60 * 60  # reset link valid for one hour (P5, open decision O2)


INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "drf_spectacular",
    "core",
    "user",
]

MIDDLEWARE = [
    "core.observability.RequestIdMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "user.middleware.SessionAbsoluteLifetimeMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "app_settings.urls"
WSGI_APPLICATION = "app_settings.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

DATABASES = {
    "default": database_settings(os.environ),
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-gb"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

REST_FRAMEWORK = {
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework.authentication.SessionAuthentication"],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "EXCEPTION_HANDLER": "core.exceptions.custom_exception_handler",
    "DEFAULT_PAGINATION_CLASS": "core.pagination.StandardPagination",
    "DEFAULT_THROTTLE_RATES": {
        "login": "5/min",  # Task 2.03; per IP, per process (see decision L4)
        "password_change": "5/min",  # Task 2.05 (P3); per user
        "password_reset": "5/min",  # Task 2.05 (P3); per IP, per process
        "password_reset_confirm": "5/min",  # Task 2.05 (P3); per IP, per process
    },
}

SPECTACULAR_SETTINGS = {
    "TITLE": "SharpPace API",
    "VERSION": "0.1.0",
}

LOG_LEVEL = os.environ.get("DJANGO_LOG_LEVEL", "INFO").upper()
LOGGING_FORMAT = os.environ.get("LOG_FORMAT", "json").lower()

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {
        "request_context": {"()": "core.observability.RequestContextFilter"},
    },
    "formatters": {
        "json": {"()": "core.observability.JsonFormatter"},
        "text": {
            "format": "%(asctime)s %(levelname)s %(name)s [%(request_id)s] %(message)s",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": LOGGING_FORMAT,
            "filters": ["request_context"],
        },
    },
    "root": {"handlers": ["console"], "level": LOG_LEVEL},
}

AUTH_USER_MODEL = "user.User"
```

**Settings note for the owner.** `prod.py` is not changed by this proposal. Production must set `DJANGO_DEFAULT_FROM_EMAIL` and `FRONTEND_URL` (an `https://` origin) in the environment. The defaults are for local development only (O3).

---

## 6. Test mapping

Every test below is in the working tree. Red status is from section 4.

| Test (file: function) | Decision | Expected result after incorporation |
|---|---|---|
| `test_password_change.py`: `test_change_password_service_is_importable` | P1 | Pass |
| `test_password_change.py`: `test_valid_change_returns_204_with_empty_body` | P1 | Pass |
| `test_password_change.py`: `test_new_password_logs_in_and_old_password_is_refused` | P1 | Pass |
| `test_password_change.py`: `test_change_keeps_the_current_session` | P1 | Pass |
| `test_password_change.py`: `test_change_invalidates_other_sessions` | P1, P7 | Pass (security) |
| `test_password_change.py`: `test_wrong_current_password_returns_400_and_keeps_password` | P1 | Pass (security) |
| `test_password_change.py`: `test_weak_new_password_returns_400_with_field_error` (3 cases: too short, numeric-only, same as email) | P2 | Pass |
| `test_password_change.py`: `test_anonymous_change_returns_403_and_keeps_password` | R2, P1 | Pass (security) |
| `test_password_change.py`: `test_change_without_csrf_token_is_refused_and_keeps_password` | P9 pattern (K5) | Pass (security) |
| `test_password_change.py`: `test_missing_fields_return_400` | P1 | Pass |
| `test_password_change.py`: `test_repeated_wrong_current_password_is_throttled` | P3 | Pass (security) |
| `test_password_change.py`: `test_get_is_not_allowed` | P1 | Pass |
| `test_password_reset.py`: `test_reset_token_lifetime_is_one_hour` | P5 | Pass (needs `PASSWORD_RESET_TIMEOUT`) |
| `test_password_reset.py`: `test_frontend_url_setting_is_configured` | Amos email pattern | Pass (needs `FRONTEND_URL`) |
| `test_password_reset.py`: `test_reset_services_are_importable` | 5a | Pass |
| `test_password_reset.py`: `test_known_email_returns_202_with_empty_body_and_sends_one_email` | P4 | Pass |
| `test_password_reset.py`: `test_unknown_email_gets_202_and_no_email` | P4 | Pass (security, anti-enumeration) |
| `test_password_reset.py`: `test_known_and_unknown_email_responses_are_identical` | P4 | Pass (security) |
| `test_password_reset.py`: `test_deactivated_account_gets_202_and_no_email` | P4 | Pass (security) |
| `test_password_reset.py`: `test_email_link_carries_the_public_id_not_the_pk` | P8 | Pass (security) |
| `test_password_reset.py`: `test_email_link_points_at_the_frontend_reset_route` | Amos email pattern | Pass |
| `test_password_reset.py`: `test_email_never_contains_the_password_hash` | Security rule 6 | Pass (security) |
| `test_password_reset.py`: `test_invalid_email_input_returns_400` (3 cases: missing, blank, malformed) | P4 | Pass |
| `test_password_reset.py`: `test_repeated_reset_requests_are_throttled` | P3 | Pass (security) |
| `test_password_reset.py`: `test_reset_request_without_csrf_token_is_refused` | P9 | Pass (security) |
| `test_password_reset.py`: `test_get_is_not_allowed_on_reset_request` | P4 | Pass |
| `test_password_reset.py`: `test_valid_link_and_new_password_return_204_with_empty_body` | P8 | Pass |
| `test_password_reset.py`: `test_new_password_logs_in_and_old_password_is_refused` | P8 | Pass |
| `test_password_reset.py`: `test_confirm_does_not_sign_the_user_in` | P6 | Pass (security) |
| `test_password_reset.py`: `test_reset_ends_every_existing_session` | P7 | Pass (security) |
| `test_password_reset.py`: `test_reused_token_is_refused` | P8 (single use) | Pass (security) |
| `test_password_reset.py`: `test_expired_token_is_refused` | P5 | Pass (security) |
| `test_password_reset.py`: `test_tampered_token_is_refused` | P8 | Pass (security) |
| `test_password_reset.py`: `test_token_is_refused_after_the_password_changes` | P8 | Pass (security) |
| `test_password_reset.py`: `test_link_for_an_account_deactivated_after_the_email_is_refused` | P8 | Pass (security) |
| `test_password_reset.py`: `test_invalid_links_all_get_the_same_response` | P8 | Pass (security, one answer) |
| `test_password_reset.py`: `test_weak_new_password_returns_400_and_keeps_the_token_usable` | P2, P8 | Pass |
| `test_password_reset.py`: `test_missing_confirm_fields_return_400` (4 cases) | P8 | Pass |
| `test_password_reset.py`: `test_confirm_without_csrf_token_is_refused_and_keeps_password` | P9 | Pass (security) |
| `test_password_reset.py`: `test_repeated_confirm_attempts_are_throttled` | P3 | Pass (security) |
| `test_password_reset.py`: `test_get_is_not_allowed_on_confirm` | P8 | Pass |
| `test_logout.py` (17 tests) | 2.04, unchanged | Pass (control, already passing; refactored to shared helpers, assertions unchanged) |

Totals: 48 new test cases, and the 17 logout cases, which are already in the 299 baseline. Expected after incorporation: the 48 new cases pass and the rest of the suite is unchanged, so the full suite should be 347 passed (299 + 48), 1 skipped, with coverage at 100%.

---

## 7. Test expectations (summary)

- Red now: 48 new cases fail for the reasons in section 4. 17 logout cases pass.
- After incorporation: 347 passed, 1 skipped, coverage 100% (299 baseline, which includes the 17 logout tests, plus 48 new). The owner reports the actual numbers (CLAUDE.md section 4, step 8).
- Ruff check and format must pass on the whole backend after incorporation.

---

## 8. Open decisions for the owner

| ID | Question | Recommendation | Alternatives and trade-offs |
|---|---|---|---|
| O1 | Send reset email now, synchronously, or with Celery? | **Synchronous now.** Record the timing gap as an open risk. Revisit with Celery in Task 11.03 or Task 2.06, whichever comes first | (B) Add Celery now: new dependency, needs approval, moves Phase 11 work into Phase 2. Removes the timing gap. (C) Pad the response to a fixed minimum time: no dependency, but a slow SMTP can still show. |
| O2 | Reset link lifetime | **One hour** (P5) | Ten minutes, as Amos's pattern: safer if links are read on shared machines, but tighter for users who check email later. |
| O3 | `FRONTEND_URL` and `DEFAULT_FROM_EMAIL` | Keep the local defaults in `base.py`. The owner sets both in production. The SPA route `/reset-password` is a contract the frontend must implement | Make them required (no default): breaks local setup until `.env` sets them. |
| O4 | Throttle rates | **5 per minute** for each endpoint (as login) | Lower for reset request, to slow mail flooding. |
| O5 | Reset request response | **`202`, empty body** (P4) | `204`, as logout. `202` says "accepted for processing", which is closer to what happens. |

---

## 9. Recommendations, not applied (CLAUDE.md section 8a point 5)

| Item | Current | Recommendation | Cost and risk |
|---|---|---|---|
| Per-account throttle on reset and login | IP only (L4, P3) | Add a per-email attempt counter (Amos recommendations). Needs a cache key per normalised email | Cache per process, so it is weak across workers until Redis is approved (open item L4). Adds one cache write per request |
| Redis-backed cache for throttles | LocMem, per process | Redis, from the approved stack | Needs owner approval (`redis` is a new dependency). Limits are per process until then |
| Celery for email | Synchronous | Task with a `user public_id` argument, so the token is built inside the task and not sent through the broker (Amos rule) | New dependency. Roadmap Task 11.03 |
| Clear stale sessions | Rows stay until expiry after a password change | Run `clearsessions` on a schedule | Operational task, no code |

---

## 10. Checklist (Amos `amos-drf-never.md` and CLAUDE.md section 6)

- No password, token or hash in a response, a log, or an email body.
- No tenant or user id from the frontend. The password change uses `request.user`.
- No authentication bypass: every protected view declares `IsAuthenticated`.
- No `print`, no `TODO` left in code.
- No migration. No new dependency.
- Reset errors are one message for every cause.
- Throttles cover all three endpoints.

---

## 11. Sources and status

This proposal is the Task 2.05 plan and review. Status: **AWAITING PROJECT-OWNER APPROVAL.** The owner decides O1 to O5, incorporates section 5, and reports the test results. Once approved, the proposal is merged into `phase-02-spec.md` and removed from `proposals/`, and `task-status.md` is updated in the same change.

AWAITING PROJECT-OWNER APPROVAL — DO NOT IMPLEMENT DIRECTLY IN IDE.
