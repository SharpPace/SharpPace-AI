# Task 2.04 — Logout and token revocation: implementation proposal

**Phase:** 2 — Identity and authentication
**Status:** Approved 2026-12-07 (K1 to K5 as recommended). Approved for manual incorporation: the owner applies section 5. Recorded in `phase-02-spec.md`.

---

## 1. Scope

Task 2.04 adds `POST /api/auth/logout/`. It ends the caller's session on the server and clears the session cookie. The phase file (`PHASE-02.md`, Task 2.04) asks for these behaviours:

- Valid logout.
- Invalid token.
- Repeated logout.
- Revoked token behaviour.
- Expired credentials.

Task 2.01 changed the model from tokens to server-side sessions (`django_session`). In this project the "token" is the `sessionid` cookie, so revocation means deleting the session row and refusing the old cookie. No token blacklist, no simplejwt, and no new dependency are needed.

Out of scope: password-change session invalidation (Task 2.05), and "sign out all devices" (not in the phase scope).

---

## 2. Source check (CLAUDE.md section 8a)

### 2.1 Sources consulted

| Source | What it says | Adopted, kept, or recommended |
|---|---|---|
| `amos-remote` → `AmosDrf` `llms.txt` | Index of DRF packs. Overview and routing table. | Adopted: fetched the packs that match this task. |
| `AmosDrf` `amos-drf-auth-jwt.md` (OneUp variant) | Logout takes a refresh token and blacklists it (simplejwt). Reset blacklists all outstanding refresh tokens. | **Kept the approved project decision.** Task 2.01 approved server-side sessions, not JWT, and forbids a new dependency. The equivalent is deleting the session row. The "blacklist all tokens" step maps to Task 2.05 (session invalidation on password change). |
| `AmosDrf` `amos-drf-auth-permissions.md` | Every view declares `authentication_classes` and `permission_classes`. Public actions use `AllowAny`. Token base (`TokenAuthentication`). | **Adopted** the explicit-declaration rule. Kept `SessionAuthentication` (approved). |
| `AmosDrf` `amos-drf-test-matrix.md` (Auth flows) | Logout blacklists the token. Unknown email gives the same response as a known one. | **Adopted** the test idea. Each blacklist row becomes a session row check (tests in `test_logout.py`). Same-response rule adopted for forged and anonymous logout (K3). |
| `AmosDrf` `amos-drf-workflow-tdd.md` | Plan, then gate, then failing tests, then code. | **Adopted.** This document is the plan. Tests are red (section 6). |
| Context7 `/django/django` (Django 5.2 docs) | `logout(request)` clears the session data for the request and calls `request.session.flush()`. `flush()` deletes the session data and the session cookie. `logout()` does not raise when no user is logged in. | **Adopted.** `logout_user` calls Django's `logout()`. |
| Context7 `/encode/django-rest-framework` | `SessionAuthentication` returns `403` for unauthenticated denied requests. CSRF applies only to authenticated requests. DRF's docs say login views should always have CSRF validation applied. `APIClient(enforce_csrf_checks=True)` enables the check in tests. | **Adopted.** CSRF on logout for authenticated requests comes from DRF. Anonymous CSRF on logout is recommended in decision K5. |
| Context7 `/django/django` (HttpResponse, `status`) | `HttpResponse(status=204)` returns the status with no body. | **Adopted.** `Response(status=204)` returns an empty body. |
| Project `user/services.py`, `user/views.py`, `app_settings/urls.py` (Tasks 2.02 and 2.03) | Views call services. Public views use `AllowAny` and `SessionAuthentication`, and `csrf_protect` on `post`. Errors use `core.exceptions`. | **Adopted.** Same pattern as `LoginView` and `RegisterView`. |

### 2.2 Conflicts

- AmosDrf JWT logout blacklists a refresh token. The project approved sessions (Task 2.01). **Project decision kept.**
- AmosDrf says anonymous requests need no CSRF in DRF. The project's login and registration use `csrf_protect` on anonymous POSTs (decisions L6 and D2). Logout is recommended to follow the same rule (K5). **Owner decides.**

---

## 3. Design

### 3.1 Behaviour

| Request | Response | Effect |
|---|---|---|
| `POST /api/auth/logout/`, valid session, valid CSRF | `204`, empty body | Session row deleted. `sessionid` cookie cleared. |
| `POST`, no session | `204`, empty body | Nothing to delete. |
| `POST`, forged or replayed cookie | `204`, empty body | Nothing deleted for that id. No other session affected. |
| `POST`, session idle-expired | `204`, empty body | Expired row deleted by the cookie lookup (K4, option B). |
| `POST`, session past `SESSION_ABSOLUTE_AGE` | `204`, empty body | The Task 2.03 middleware deletes the row first. Logout then sees an anonymous request. |
| `POST`, authenticated, no CSRF token | `403` | Refused by DRF `SessionAuthentication`. Session kept. |
| `POST`, anonymous, no CSRF token | `403` (if K5 approved) | Refused by `csrf_protect`. |
| `GET` | `405` | Only `POST` is allowed. |

### 3.2 Decisions (for owner approval)

| ID | Decision | Recommendation and reason |
|---|---|---|
| K1 | Route `POST /api/auth/logout/`, name `auth-logout`. Response `204`, no body. | Recommended. Matches the 2.01 table ("Logout returns `204`"). |
| K2 | Logout ends only the current session. Other sessions of the same user stay valid. | Recommended. Matches 2.01 ("`logout()` clears the session"). "Sign out everywhere" would need Task 2.05 or a later task. |
| K3 | Anonymous, repeated, forged, replayed and expired logout all return the same `204` with the same body. | Recommended. Matches 2.01 ("An anonymous logout also returns `204`"). Stops the response from revealing whether a session existed. |
| K4 | Logout uses Django's `logout()`, which flushes the session row and clears the cookie. It also deletes the row named by the cookie, because Django's flush skips an expired row (option B, approved 2026-12-07). | Recommended. Uses the framework's own revocation, plus one lookup by cookie id for expired rows. Verified by `test_logout_after_idle_expiry_returns_204_and_removes_the_row`. |
| K5 | `csrf_protect` on the anonymous path too, so a tokenless anonymous `POST` returns `403`. | **Recommended, owner decision.** Blocks logout CSRF (a third-party page signing a user out). Same rule as login (L6) and registration (D2). The cost: the SPA must hold a CSRF cookie before logout, which it already needs for login. If not approved, delete `test_anonymous_logout_without_csrf_token_is_refused` and remove the `@method_decorator` line in section 5.2. |

### 3.3 Database impact

None. No model, no migration. Logout deletes rows from the existing `django_session` table, which Task 2.01 already uses.

### 3.4 Security impact

- Logout removes the server-side session, so a copied cookie stops working at once. This is the revocation the phase file asks for.
- No response reveals whether a session existed (K3).
- Logout cannot affect another user's session. A forged cookie deletes only its own id, which is usually absent.
- Authenticated logout is CSRF-protected by DRF. Anonymous logout is CSRF-protected if K5 is approved.

### 3.5 Dependencies

None added.

### 3.6 Settings

No settings change. Uses the Task 2.01 settings already in `base.py`.

---

## 4. Summary of the change

| File | Action | Owner applies? |
|---|---|---|
| `backend/app/user/services.py` | Modified: adds `logout_user` (section 5.1) | Yes (backend code) |
| `backend/app/user/views.py` | Modified: adds `LogoutView` (section 5.2) | Yes |
| `backend/app/app_settings/urls.py` | Modified: adds the logout route (section 5.3) | Yes |
| `backend/app/user/tests/conftest.py` | New, tests only (shared fixtures and throttle clearing) | No: written by me (tests) |
| `backend/app/user/tests/helpers.py` | New, tests only (shared constants and session helpers) | No: written by me (tests) |
| `backend/app/user/tests/test_logout.py` | New, tests only (red, 17 tests) | No: written by me (tests) |
| `backend/app/user/tests/test_login.py` | Modified, tests only: fixtures and helpers moved to shared files, behaviour unchanged | No: written by me (tests) |
| `backend/app/user/tests/test_registration.py` | Modified, tests only: fixtures and constants moved to shared files, behaviour unchanged | No: written by me (tests) |
| `docs/engineering/task-status.md` | Modified: 2.04 status | No: docs |

---

## 5. Full content of the implementation files

Each file below is complete. The owner replaces the file with this content. Nothing is omitted.

### 5.1 `backend/app/user/services.py`

```python
"""User services (Tasks 2.02 to 2.04).

Business rules for registration, sign-in and sign-out. Views pass validated input only.
"""

from django.conf import settings
from django.contrib.auth import authenticate, get_user_model, login, logout
from django.contrib.sessions.models import Session
from django.utils import timezone
from rest_framework import status

from core.exceptions import DomainError
from user.models import normalize_email

SESSION_LOGIN_AT_KEY = "login_at"


class InvalidCredentialsError(DomainError):
    """Unknown email, wrong password, or inactive account. Maps to HTTP 400."""

    status_code = status.HTTP_400_BAD_REQUEST
    code = "invalid_credentials"

    def __init__(self):
        super().__init__("Invalid email or password.")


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
```

### 5.2 `backend/app/user/views.py`

```python
"""User views (Tasks 2.02 to 2.04).

Public endpoints. Authentication classes follow the Task 2.01 session decision.
"""

from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect
from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from user.serializers import AccountSerializer, LoginSerializer, RegisterSerializer
from user.services import login_user, logout_user, register_user
from user.throttles import LoginRateThrottle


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
```

### 5.3 `backend/app/app_settings/urls.py`

```python
"""Root URL configuration."""

from django.conf import settings
from django.urls import path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from core.views import db_health, health
from user.views import LoginView, LogoutView, RegisterView

urlpatterns = [
    path("health/", health, name="health"),
    path("health/db/", db_health, name="health-db"),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/auth/register/", RegisterView.as_view(), name="auth-register"),
    path("api/auth/login/", LoginView.as_view(), name="auth-login"),
    path("api/auth/logout/", LogoutView.as_view(), name="auth-logout"),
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

---

## 6. Test plan and red run

### 6.1 Test files (already in the working tree; tests are written directly per CLAUDE.md section 4)

- `backend/app/user/tests/test_logout.py`: 17 test functions, of which one is a unit test (`test_logout_service_is_importable`) and 16 are `django_db` tests. Section 6.3 maps each one.
- `backend/app/user/tests/conftest.py`: shared `api`, `csrf_api` and `user` fixtures, and the throttle cache clear, now autouse for every `user` test module.
- `backend/app/user/tests/helpers.py`: shared constants (`LOGIN_URL`, `LOGOUT_URL`, `PROBE_URL`, `PROBE_URLCONF`, `PASSWORD`, `EMAIL`) and `login`, `logged_in`, `session_key`.
- `backend/app/user/tests/test_login.py` and `test_registration.py`: now import the shared fixtures and helpers. No assertion changed.

### 6.2 Red run (actual)

Command (repo root): `.\scripts\run-backend-tests.ps1 user/tests/test_logout.py --no-cov -q -rA`

| Discovered | Passed | Failed | Skipped | Failure reason |
|---|---|---|---|---|
| 17 | 0 | 17 | 0 | 16 fail with `404` on `/api/auth/logout/` (route missing). 1 fails with `ImportError: cannot import name 'logout_user'`. No failure comes from a fixture or setup error. |

Full backend suite at the same point, command `.\scripts\run-backend-tests.ps1 -q`:

| Discovered | Passed | Failed | Skipped |
|---|---|---|---|
| 300 | 282 | 17 (all in `test_logout.py`) | 1 (existing audit check) |

`test_login.py` and `test_registration.py` after the shared-fixture change: 62 passed (29 + 33), the same as before.

Lint: `python -m ruff check .` passes. `python -m ruff format --check .` passes (46 files).

### 6.3 Test mapping

| Test | Behaviour | Decision | Red reason | Expected after incorporation |
|---|---|---|---|---|
| `test_logout_service_is_importable` | Logic in `user/services.py` | K4 | ImportError | Pass |
| `test_valid_logout_returns_204_with_empty_body` | Valid logout | K1 | 404 | Pass |
| `test_logout_deletes_the_session_row` | Valid logout deletes the row | K4 | 404 | Pass |
| `test_logout_clears_the_session_cookie` | Cookie value emptied | K4 | 404 | Pass |
| `test_old_cookie_is_refused_after_logout` | Revoked cookie refused | K4 | 404 | Pass |
| `test_logout_ends_only_the_current_session` | Other device stays signed in | K2 | 404 | Pass |
| `test_repeated_logout_returns_204` | Repeated logout | K1, K3 | 404 | Pass |
| `test_anonymous_logout_returns_204` | No session | K3 | 404 | Pass |
| `test_replayed_cookie_logout_returns_204` | Deleted session id | K3 | 404 | Pass |
| `test_forged_cookie_logout_returns_the_same_response_as_anonymous` | Same body for forged and anonymous | K3 | 404 | Pass |
| `test_forged_cookie_logout_deletes_no_other_session` | Forged id deletes no other row | K3, K4 | 404 | Pass |
| `test_login_after_logout_issues_a_new_session_key` | New login gets a new key | K4 | 404 | Pass |
| `test_logout_after_idle_expiry_returns_204_and_removes_the_row` | Idle expired session | K3, K4 | 404 | Pass |
| `test_logout_after_absolute_expiry_returns_204_and_removes_the_row` | Absolute expired session | K3, K4 | 404 | Pass |
| `test_authenticated_logout_without_csrf_token_is_refused_and_keeps_the_session` | Authenticated CSRF | Task 2.01 (DRF) | 404 | Pass (`403`) |
| `test_anonymous_logout_without_csrf_token_is_refused` | Anonymous CSRF | K5 | 404 | Pass (`403`) if K5 approved |
| `test_get_is_not_allowed` | GET refused | K1 | 404 | Pass (`405`) |

Note on expected results: the "Expected after incorporation" column is a prediction from the design and Django/DRF documentation. It is not a result. The owner runs the suite after incorporation and reports actual results (CLAUDE.md section 4, step 8).

---

## 7. Process after approval

1. Owner approves K1 to K5, or changes them.
2. Owner incorporates section 5 (three files).
3. Owner or I run `.\scripts\run-backend-tests.ps1` and report actual results.
4. If a test fails because of the implementation, I propose a corrected full file and wait.
5. After green, `phase-02-spec.md` records the approved 2.04 decisions and `task-status.md` moves 2.04 to Completed. The proposal file is removed.

---

AWAITING PROJECT-OWNER APPROVAL — DO NOT IMPLEMENT DIRECTLY IN IDE.
