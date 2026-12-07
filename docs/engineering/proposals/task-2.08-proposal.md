# Task 2.08 — Authentication APIs: proposal

**Phase:** 2 (Identity and authentication). **Branch:** `task/2.08-authentication-apis`, to be cut from the working tree of `task/2.07-account-lifecycle` (2.07 is not yet committed, so 2.08 stacks on it). **Status:** Approved by the project owner with Q1 (no refresh endpoint), Q2 (keep `{"detail", "code"}`) and Q3 (share the `password_change` throttle scope). Approved for manual incorporation: the owner applies section 4.1 to 4.3. Tests are written and red. No application code has been changed.

**Roadmap scope (`Master-Development-Roadmap.md`, Task 2.08):** approved endpoints and contracts for registration, login, logout, refresh, password change, password reset, email verification, profile retrieval, profile update.

## 1. What already exists

Most of the list is built by earlier tasks. Task 2.08 closes the gaps and fixes the contract. Gap analysis:

| Roadmap item | State before 2.08 | 2.08 action |
|---|---|---|
| Registration | `POST /api/v1/auth/register/` (2.02) | Contract checked by the shared test file. No code change. |
| Login | `POST /api/v1/auth/login/` (2.03) | No code change. |
| Logout | `POST /api/v1/auth/logout/` (2.04) | No code change. |
| Refresh | No endpoint. Task 2.01 decided sliding renewal, not refresh tokens. | Question Q1 (no new endpoint recommended). |
| Password change | `POST /api/v1/auth/password/change/` (2.05) | No code change. |
| Password reset | Request and confirm (2.05) | No code change. |
| Email verification | Verify and resend (2.06) | No code change. |
| Profile retrieval | **Missing.** The SPA has no way to read the signed-in account. | `GET /api/v1/auth/me/` (M1). |
| Profile update | **Missing route.** `update_profile` exists in the service (2.07), with no HTTP route. | `PATCH /api/v1/auth/me/` (M2). |
| CSRF cookie | **Missing.** Decisions D2, L6, P9, V6 and K5 require the SPA to hold a CSRF cookie before any anonymous POST. Those decisions assign the endpoint to 2.08 or 10.03. | `GET /api/v1/auth/csrf/` (C1). |

## 2. Decisions (proposed)

| ID | Decision (proposed) |
|---|---|
| C1 | `GET /api/v1/auth/csrf/` (name `auth-csrf`). Anonymous. Sets the `csrftoken` cookie with `ensure_csrf_cookie` and returns `204` with no body. `GET` only, so `POST` returns `405`. Closes D2 and L6 for the SPA. |
| M1 | `GET /api/v1/auth/me/` (name `auth-me`). Requires a session. Returns `200` with `{"email", "public_id", "is_verified"}`. No password, no privilege fields. Anonymous, deactivated and expired-session calls return `403` (R2). |
| M2 | `PATCH /api/v1/auth/me/`. Body `email` and `current_password`. Calls `update_profile` (2.07). Returns `200` with the profile body. Errors: `invalid_current_password`, `email_in_use`, `account_inactive`, and field errors from the serializer. `PUT` returns `405`, because a profile change always names the password and only a partial update is offered. |
| M3 | Only `email` changes through this route. Password changes stay on `password/change/` (P1). Other fields are not writable, and unknown keys are ignored. |
| M4 | Throttle applies to `PATCH` only, using `ScopedRateThrottle` with scope `password_change` (5 per minute per account). `GET` is not throttled. Sharing the scope with password change is intended: both check the current password (P3). See Q3. |
| M5 | An email change does not end the session (2.07). A real change clears `is_verified` and sends one link to the new address (A7). |
| M6 | Profile serializer extends `AccountSerializer` (2.03) with `is_verified`, so registration, login and profile share one output shape. |
| R1 | The response envelope stays `{"detail", "code"}` for Phase 2 (2.01). See Q2. |
| R2 | Unauthenticated status stays `403` (2.01). |

### Owner questions

| ID | Question | Recommendation |
|---|---|---|
| Q1 | **Refresh.** Should there be a refresh endpoint? | No. Task 2.01 decided sliding renewal: every authenticated request renews the 30-minute idle window, up to the 14-day limit. `GET /api/v1/auth/me/` is the session check the SPA uses on load. A `403` means sign in again. A refresh endpoint would add a second mechanism. |
| Q2 | **Response envelope (R1).** Keep `{"detail", "code"}`, or adopt the Amos `ok` / `message` / `results` shape? | Keep `{"detail", "code"}`. The Amos envelope is the OneUp style, and its own recommendations file notes that drf-spectacular documents the serializer, not the envelope. Changing it now would touch every endpoint already shipped. The decision can wait for Task 5.01, as 2.01 says. |
| Q3 | **Profile throttle budget.** Share the `password_change` budget (5 per minute per account), or use a separate scope? | Share it. Both checks compare the current password, so one budget limits guessing through either route. A separate scope would need a new `DEFAULT_THROTTLE_RATES` entry in settings, which the owner would then apply. |

## 3. Source check

The mandatory source check (CLAUDE.md section 8a) was done before this proposal.

### Sources consulted

| Source | What it says | Outcome |
|---|---|---|
| `amos-remote` `list_doc_sources` (AmosDrf) | Index of the DRF pack. | Used to pick the files below. |
| `amos-drf-auth-permissions.md` | Protected views set `authentication_classes` and `permission_classes`. The "me" endpoint is `RetrieveUpdateAPIView` with `get_object` returning `request.user`. Amos tests expect `401` for unauthenticated calls. | **Adopted:** the "me" pattern and explicit permissions. **Kept project decision:** `403` (R2). |
| `amos-drf-view-viewset.md` | Thin views. Declare auth and permissions on every view. Call the serializer with `is_valid(raise_exception=True)`, then the service. | **Adopted.** Business rules stay in `user/services.py`. |
| `amos-drf-serializer.md` | Explicit `fields`. Output and input serializers separate. Fat serializers for validation, thin views. | **Adopted:** `ProfileSerializer` and `ProfileUpdateSerializer` are separate. |
| `amos-drf-urls-routing.md` | Explicit `name=` on plain views. | **Adopted:** `auth-csrf` and `auth-me`. The project's `api/v1/` mount is kept, not Amos's `api/v1/user/`. |
| `amos-drf-response-envelope.md` | `ok` / `message` / `results` in OneUp. Known drift in the pagination keys. | **Raised as Q2.** Not adopted in 2.08. |
| `amos-drf-recommendations.md` | Propose, never apply. Notes `UserRateThrottle` for authenticated writes, and drf-spectacular versus the envelope. | **Adopted in part:** per-account throttling on the write (M4). **Raised:** the envelope (Q2). |
| Context7 `/encode/django-rest-framework` at `3.18.3` (pinned in `requirements/base.txt`) | `UpdateModelMixin.partial_update` calls `update` with `partial=True`. `get_object` may return the user and must call `check_object_permissions`. | **Adopted.** `update` is overridden, and the generic view's permission check still applies. |
| Context7 `/django/django` at `5.2.20` (pinned) | `ensure_csrf_cookie` forces the CSRF cookie onto the response. | **Adopted** for C1. |
| `backend/app/core/exceptions.py` (project code) | `DomainError` subclasses map to `{"detail", "code"}`. | **Kept.** Profile errors use the existing service errors. |
| `backend/app/user/services.py` (project code) | `update_profile` (2.07) already checks active state, password, normalization, uniqueness and the verification reset. | **Reused unchanged.** |

## 4. Files

### 4.1 Changed: `backend/app/user/views.py` (full file)

```python
"""User views (Tasks 2.02 to 2.08).

Public endpoints use session authentication (Task 2.01). Throttles follow L4 (login),
P3 (password endpoints and profile update), and V5 and V6 (email verification).
"""

from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
from rest_framework import generics, status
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
    ProfileSerializer,
    ProfileUpdateSerializer,
    RegisterSerializer,
    VerifyEmailSerializer,
)
from user.services import (
    change_password,
    complete_password_reset,
    login_user,
    logout_user,
    register_user,
    request_password_reset,
    resend_verification_email,
    update_profile,
    verify_email,
)
from user.throttles import IpScopedRateThrottle, LoginRateThrottle


class CsrfView(APIView):
    """Issue the CSRF cookie the SPA needs before an anonymous POST (C1, D2, L6, P9, V6, K5)."""

    authentication_classes = [SessionAuthentication]
    permission_classes = [AllowAny]
    http_method_names = ["get", "head", "options"]

    @method_decorator(ensure_csrf_cookie)
    def get(self, request):
        """Return 204 and set the CSRF cookie. No body."""
        return Response(status=status.HTTP_204_NO_CONTENT)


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


class ProfileView(generics.RetrieveUpdateAPIView):
    """Read the signed-in profile (GET) or change its email (PATCH) (M1, M2, M4, A5, A7).

    PUT is not offered. A profile change always names the current password, so only
    a partial update is accepted. The email rules are in user/services.py (update_profile).
    """

    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated]
    serializer_class = ProfileSerializer
    http_method_names = ["get", "patch", "head", "options"]
    # Shares the password_change budget on purpose: both routes check the current password (P3).
    throttle_scope = "password_change"

    def get_throttles(self):
        """Limit the password check (PATCH) only. Reading the profile is not throttled."""
        if self.request.method == "PATCH":
            return [ScopedRateThrottle()]
        return []

    def get_object(self):
        """Return the signed-in account (M1)."""
        return self.request.user

    def update(self, request, *args, **kwargs):
        """Validate the input and call update_profile (M2). Partial updates only."""
        serializer = ProfileUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = update_profile(
            request.user,
            email=serializer.validated_data["email"],
            current_password=serializer.validated_data["current_password"],
        )
        return Response(ProfileSerializer(user).data, status=status.HTTP_200_OK)


class PasswordResetRequestView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [AllowAny]
    throttle_classes = [IpScopedRateThrottle]
    throttle_scope = "password_reset"

    @method_decorator(csrf_protect)
    def post(self, request):
        serializer = PasswordResetRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        # Same 202 whether, or not the account exists (P4).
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


class VerifyEmailView(APIView):
    """Confirm an address with the emailed link (V3, V6). Anonymous. Does not sign in."""

    authentication_classes = [SessionAuthentication]
    permission_classes = [AllowAny]
    throttle_classes = [IpScopedRateThrottle]
    throttle_scope = "email_verify"

    @method_decorator(csrf_protect)
    def post(self, request):
        serializer = VerifyEmailSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        verify_email(
            uid=serializer.validated_data["uid"],
            token=serializer.validated_data["token"],
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class ResendVerificationView(APIView):
    """Send a new verification link to the signed-in account (V5)."""

    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated]
    # Authenticated requests are keyed by user id, so the limit applies per account (V5).
    # SessionAuthentication enforces CSRF for this endpoint (authenticated POST).
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "email_verification_resend"

    def post(self, request):
        resend_verification_email(request.user)
        return Response(status=status.HTTP_202_ACCEPTED)
```

**Note on `ProfileView.throttle_scope`.** DRF's `ScopedRateThrottle` reads `view.throttle_scope`. The class attribute gives the scope, and `get_throttles` decides which requests are throttled. Only `PATCH` is limited.

### 4.2 Changed: `backend/app/user/urls.py` (full file)

```python
"""URL routes for the `user` app (Tasks 2.02 to 2.08).

Included by app_settings/urls.py under `api/v1/`, so the full paths are
`/api/v1/auth/...`. Route names are unchanged.
"""

from django.urls import path

from user.views import (
    CsrfView,
    LoginView,
    LogoutView,
    PasswordChangeView,
    PasswordResetConfirmView,
    PasswordResetRequestView,
    ProfileView,
    RegisterView,
    ResendVerificationView,
    VerifyEmailView,
)

urlpatterns = [
    path("auth/csrf/", CsrfView.as_view(), name="auth-csrf"),
    path("auth/register/", RegisterView.as_view(), name="auth-register"),
    path("auth/login/", LoginView.as_view(), name="auth-login"),
    path("auth/logout/", LogoutView.as_view(), name="auth-logout"),
    path("auth/me/", ProfileView.as_view(), name="auth-me"),
    path("auth/password/change/", PasswordChangeView.as_view(), name="auth-password-change"),
    path(
        "auth/password/reset/",
        PasswordResetRequestView.as_view(),
        name="auth-password-reset",
    ),
    path(
        "auth/password/reset/confirm/",
        PasswordResetConfirmView.as_view(),
        name="auth-password-reset-confirm",
    ),
    path("auth/email/verify/", VerifyEmailView.as_view(), name="auth-email-verify"),
    path(
        "auth/email/verify/resend/",
        ResendVerificationView.as_view(),
        name="auth-email-verify-resend",
    ),
]
```

### 4.3 Changed: `backend/app/user/serializers.py` (full file)

```python
"""Serializers for the `user` app (Tasks 2.02 to 2.08).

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


class ProfileSerializer(AccountSerializer):
    """Output shape for the signed-in profile (M1, M6)."""

    is_verified = serializers.BooleanField(read_only=True)


class ProfileUpdateSerializer(serializers.Serializer):
    """Input for a profile update (M2, M3). Only the email and the current password are read."""

    email = serializers.EmailField(max_length=254)
    current_password = _password_field()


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


class VerifyEmailSerializer(serializers.Serializer):
    """Input for the verification link (V6). The service checks the link."""

    uid = serializers.CharField(max_length=128)
    token = serializers.CharField(max_length=512)
```

### 4.4 Unchanged: `backend/app/user/services.py`

No change. `update_profile` (2.07) already provides the rules M2 needs: active check, current password, normalization, same-address no-op, the case-insensitive uniqueness constraint in a savepoint, verification reset, and the link to the new address.

### 4.5 Unchanged: `backend/app/user/tests/helpers.py` (2 constants added)

Adds `CSRF_URL = "/api/v1/auth/csrf/"` and `ME_URL = "/api/v1/auth/me/"`. This is the only change to a test helper. Existing assertions are untouched.

### 4.6 Test file (written, red): `backend/app/user/tests/test_profile_and_csrf.py`

The file is already in the working tree, written before this proposal as CLAUDE.md step 4 requires. It is not repeated here. Each test is listed in the mapping in section 6.

## 5. Database and security impact

- **Database:** none. No model, field or migration. `update_profile` already exists.
- **Settings:** none. Reusing the `password_change` scope adds no setting (Q3).
- **Dependencies:** none.
- **Security:**
  - `GET /me/` returns only the three fields listed in M1. It never returns the password hash, privilege flags or `is_active`.
  - `PATCH /me/` needs the session, the CSRF token (DRF enforces it for an authenticated `PATCH`), the current password and the per-account throttle. Wrong passwords and address reuse are refused with generic errors.
  - Mass assignment is blocked. The serializer reads only `email` and `current_password`, so `is_staff`, `is_superuser`, `is_verified` and `public_id` in the body are ignored. The test checks this.
  - The CSRF route only sets a cookie. It exposes no account data.
  - A deactivated or expired-session account gets `403` on every new route (ModelBackend and the absolute-lifetime middleware, 2.03 and 2.07).
- **Open risk, recorded:** an address change does not end other sessions. That is the approved 2.07 behaviour, and it is consistent with the password-change rule (P7), which covers passwords only. Reconsider only if the owner asks.

## 6. Test mapping

Command for the red run: `.\scripts\run-backend-tests.ps1 user/tests/test_profile_and_csrf.py --no-cov` (from the repo root).
Result at the red stage: **22 collected, 21 failed, 1 passed.** The failures are the missing routes (`404`). The one pass is the guard that an anonymous login without a CSRF token is still refused (`403`), which is current behaviour.

| Test | Covers | Red reason |
|---|---|---|
| `test_csrf_route_sets_the_csrf_cookie_and_returns_204` | C1 | 404 |
| `test_csrf_route_accepts_only_get` | C1 | 404 |
| `test_token_from_csrf_route_lets_an_anonymous_login_past_csrf` | C1, L6 | `KeyError: csrftoken` (no cookie) |
| `test_anonymous_login_without_csrf_token_is_still_refused` | L6, K5 (guard) | **Passes now** |
| `test_profile_requires_a_session` | M1 | 404 |
| `test_profile_returns_email_public_id_and_verified_flag` | M1, M6 | 404 |
| `test_profile_exposes_no_privilege_or_secret_fields` | M1 | 404 (non-JSON body) |
| `test_profile_of_a_deactivated_account_is_refused` | M1, 2.07 | 404 |
| `test_profile_refused_when_the_session_passed_its_absolute_lifetime` | M1, L7 | 404 |
| `test_profile_update_requires_a_session` | M2 | 404 |
| `test_profile_update_changes_the_email_and_returns_the_profile` | M2, M6 | 404 |
| `test_profile_update_sends_verification_to_the_new_address_only` | M5, A7 | No mail sent (404) |
| `test_profile_update_with_the_same_address_sends_nothing` | M2 | 404 |
| `test_profile_update_keeps_the_current_session_valid` | M5 | 404 |
| `test_profile_update_with_a_wrong_password_changes_nothing` | M2 | 404 |
| `test_profile_update_to_an_address_in_use_in_any_case_is_refused` | M2, A5 | 404 |
| `test_profile_update_rejects_an_invalid_address_with_a_field_error` | M2 | 404 |
| `test_profile_update_requires_the_current_password_field` | M2 | 404 |
| `test_profile_update_ignores_privilege_and_identity_fields` | M3 | 404 |
| `test_profile_update_does_not_accept_put` | M2 | 404 |
| `test_profile_update_is_throttled_per_account` | M4, P3 | 404 |
| `test_profile_update_with_a_new_password_is_not_a_password_change` | M3, P1 | 404 |

Tests in other files are not changed by 2.08. The full backend suite is run after the owner incorporates the code.

## 7. Decisions outside 2.08

- **Old-address notice (2.07 Q4).** Still deferred, as the owner decided. It needs a template and copy, so it is a separate task after 2.08.
- **Mount the Django admin (2.07 Q2).** Still deferred.
- **Phase 2 open decisions** in `PHASE-02.md`: AUDIT, ACCOUNTS and the Task 2.09 decisions are unaffected.

## 8. Owner incorporation steps

1. Confirm Q1, Q2 and Q3 (or give other answers).
2. Incorporate section 4.1, 4.2 and 4.3 into the working tree. Section 4.4 needs no change.
3. Run `.\scripts\run-backend-tests.ps1 user/tests/test_profile_and_csrf.py --no-cov`. Expected: 22 passed.
4. Run the full suite, `.\scripts\run-backend-tests.ps1`. Expected: all tests pass, coverage 100%.
5. Run lint and format checks from `backend/app/`: `python -m ruff check .` and `python -m ruff format --check` on the changed files.

**Doc updates that follow approval:** the 2.07 proposal file still says 25 tests and omits the approved adjustments. It needs correcting. `task-status.md` and `phase-02-spec.md` need entries for 2.07 and 2.08.

## 9. Sources consulted (summary)

See section 3. The Amos DRF pack, Context7 for DRF 3.18.3 and Django 5.2.20, and the project's own code were all consulted before this proposal. No frontend or infrastructure source applies to this task.

AWAITING PROJECT-OWNER APPROVAL — DO NOT IMPLEMENT DIRECTLY IN IDE.
