# Phase 2 — Identity and authentication: approved records

Scope and task list: `PHASE-02.md`. This file holds the approved records and decisions for Phase 2 tasks, in the same role `phase-01-spec.md` plays for Phase 1.

## Task 2.01 — Authentication architecture

**Approved by the project owner on 2026-12-06.** Status: Approved for manual incorporation (see `docs/engineering/task-status.md`). The proposal file was removed after approval.

### Decisions

| Area | Decision |
|---|---|
| Mechanism | Django server-side sessions for the browser application. Token authentication (simplejwt) is not used now. MCP and service clients are decided in Phase 6 or Phase 8, in a separate proposal, because simplejwt would be a new dependency. |
| Session store | Database backend (`django_session`). No model or migration is added. |
| Absolute lifetime | 14 days from login. Enforced by a middleware added in Task 2.03. The login time is stored in the session at login. |
| Idle timeout | 30 minutes without activity. Built into Django by `SESSION_COOKIE_AGE` with `SESSION_SAVE_EVERY_REQUEST`. |
| Sliding renewal | Yes. Each request renews the idle window, but never past the 14-day absolute limit. |
| Login | `login()` cycles the session key (session fixation protection). The login time is recorded in the session. |
| Logout | `logout()` clears the session. Returns `204`. An anonymous logout also returns `204`, so logout does not reveal whether a session existed. |
| Password change | `update_session_auth_hash()` keeps the current session and invalidates the others. Required in Task 2.05. |
| Deactivated user | `ModelBackend` refuses inactive users, so the next request is unauthenticated. Tested in Task 2.07. |
| Cookies | `HttpOnly` for the session cookie. `Secure` in production (already set in `prod.py`). `SameSite=Lax`. The CSRF cookie stays readable by the client, as Django's default. |
| Browser storage | Cookies only. No tokens, session keys or passwords in `localStorage` or `sessionStorage`. |
| Unauthenticated status (R2) | `403`. The Amos pack's `401` assertion is not used, because `SessionAuthentication` returns `403`. |
| Response shape (R1) | Keep `{"detail", "code"}` for Phase 2. The envelope decision is taken before Task 5.01. |
| Login throttle (D10) | Recommended: DRF `ScopedRateThrottle` with scope `login` at 5 per minute, set in Task 2.03. The cache backend (per-process memory, or Redis from the approved stack) is decided in Task 2.03. Adding `redis` as a dependency needs owner approval. |

### Settings to incorporate manually

Owner applies these to `backend/app/app_settings/settings/base.py`. Backend settings are code, so the owner incorporates them (`CLAUDE.md` section 4).

```python
SESSION_ENGINE = "django.contrib.sessions.backends.db"
SESSION_COOKIE_AGE = 60 * 30  # idle timeout: 30 minutes
SESSION_SAVE_EVERY_REQUEST = True  # each request renews the idle window
SESSION_EXPIRE_AT_BROWSER_CLOSE = False
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_HTTPONLY = False
SESSION_ABSOLUTE_AGE = 60 * 60 * 24 * 14  # 14 days from login; read by the Task 2.03 middleware
```

`prod.py` already sets `SESSION_COOKIE_SECURE = True` and `CSRF_COOKIE_SECURE = True`.

### Consequences

- With `SESSION_SAVE_EVERY_REQUEST = True`, every authenticated request writes the session row. This is acceptable at pilot scale. Revisit if load grows.
- A user who is idle for 30 minutes must sign in again. The timeout is one setting (`SESSION_COOKIE_AGE`) and can be changed without code.
- Django has no built-in absolute cap. The 14-day limit depends on the Task 2.03 middleware, so Task 2.03 cannot close without it.

### Tests carried to later tasks

| Test | Task |
|---|---|
| Login sets an `HttpOnly` session cookie, and `Secure` in production settings | 2.03 |
| Login cycles the session key | 2.03 |
| Session older than `SESSION_ABSOLUTE_AGE` since login is logged out, even if active | 2.03 |
| Idle session past `SESSION_COOKIE_AGE` is logged out; activity renews it | 2.03 |
| Logout deletes the session; reusing the old cookie is refused; repeated and anonymous logout return `204` | 2.04 |
| Protected endpoint without a session returns `403` | 2.02 to 2.08 |
| POST without a CSRF token is refused for a session-authenticated request | 2.02, 2.03 |
| Password change invalidates other sessions and keeps the current one | 2.05 |
| Deactivated user cannot use an existing session | 2.07 |
| Login throttle returns `429` after the limit | 2.03 |

## Task 2.02 — Registration

**Approved by the project owner on 2026-12-07, as recommended.** Status: Completed (see `docs/engineering/task-status.md`). Implementation incorporated by the owner; `user/tests/test_registration.py`: 33 passed. Full backend suite at that point: 253 passed, 1 skipped, coverage 100%. The code is in the working tree and is not yet committed.

### Decisions

| ID | Decision (approved) |
|---|---|
| D1 | Duplicate email returns `400` with a field error on `email`. This reveals that the address is registered (account enumeration). Accepted. The registration throttle (D4) and email verification (Task 2.06) reduce the risk. |
| D2 | CSRF is enforced on anonymous registration POSTs with `csrf_protect` on `post`. The SPA must hold a CSRF cookie before it registers. The endpoint that issues the cookie belongs to Task 2.08 or 10.03. |
| D3 | New accounts are active immediately. Email verification (`is_verified`) is Task 2.06. |
| D4 | No registration throttle in 2.02. It can follow the cache decision in Task 2.03 (L4). |
| D5 | No password confirmation field. The client does confirmation. |
| D6 | Registration does not start a session. Sign-in is Task 2.03. |
| D7 | Validation errors keep DRF's shape (`{"field": ["message"]}`). The envelope decision (R1) is deferred to Task 5.01. |

### Notes

- Task 2.03 extracts `AccountSerializer` from `RegisterSerializer` so both endpoints share one output shape. The 2.03 proposal (section 5.2) makes that change. Apply it when 2.03 is incorporated, and re-run the 2.02 tests.
- The 2.02 proposal file (`docs/engineering/proposals/task-2.02-proposal.md`) is still in the working tree. It is removed when the owner confirms.

## Task 2.03 — Login

**Approved by the project owner on 2026-12-07, as recommended.** Status: Completed (see `docs/engineering/task-status.md`). The owner incorporated the code. Verification found one defect: the login throttle keyed authenticated requests by user id, so a successful login reset the budget and L4 was not met. The fix is `user/throttles.py` (`LoginRateThrottle`, keyed by IP on every request). Full suite after the fix: 282 passed, 1 skipped, coverage 100%.

### Decisions

| ID | Decision (approved) |
|---|---|
| L1 | Failed login returns `400` with `{"detail": "Invalid email or password.", "code": "invalid_credentials"}`. Not `401`, because Task 2.01 keeps `403` for unauthenticated requests (R2). |
| L2 | Unknown email, wrong password and inactive account return the same body. No account enumeration. |
| L3 | Login response body is `email` and `public_id`, the same shape as registration (`AccountSerializer`). The session is in the cookie, never in the body. |
| L4 | Throttle uses `ScopedRateThrottle`, scope `login`, `5/min` per IP, counting all attempts, with Django's default `LocMem` cache. The limit is per process. Redis needs separate owner approval (not in the approved stack). Tracked as an open risk until then. |
| L5 | The login time is stored in the server-side session under `login_at` (Unix seconds). |
| L6 | Sign-in enforces CSRF with `csrf_protect` on `post`, as for registration (Task 2.02, D2). |
| L7 | The absolute-lifetime middleware fails closed. An authenticated session with no `login_at`, or older than `SESSION_ABSOLUTE_AGE`, is flushed. |

### Consequences

- `login()` cycles the session key (session fixation protection, Django).
- `ModelBackend` refuses inactive users, so `authenticate()` returns `None` for them. That path returns the same error as a wrong password.
- The throttle is not shared across processes until Redis is approved. Per-account throttling is not in this task and is a recommended follow-up.
- `SESSION_SAVE_EVERY_REQUEST` writes the session row on every authenticated request. This is accepted at pilot scale (Task 2.01 consequence).
- Task 2.02 decision D2 (CSRF on registration) and L6 (CSRF on login) need a CSRF cookie issued to the SPA before sign-in or registration. The endpoint that issues it belongs to Task 2.08 or 10.03.

### Tests closed by 2.03

| Test | Status |
|---|---|
| Login sets an `HttpOnly` session cookie, and `Secure` in production settings | Passing (`test_login.py`) |
| Login cycles the session key | Passing (`test_login.py`) |
| Session older than `SESSION_ABSOLUTE_AGE` since login is logged out, even if active | Passing (`test_login.py`) |
| Idle session past `SESSION_COOKIE_AGE` is logged out; activity renews it | Passing (`test_login.py`) |
| POST without a CSRF token is refused for a session-authenticated request | Passing (`test_login.py`) |
| Login throttle returns `429` after the limit | Passing (`test_login.py`) |

## Task 2.04 — Logout and token revocation

**Approved by the project owner on 2026-12-07, decisions K1 to K5 as recommended.** Status: Completed (see `docs/engineering/task-status.md`). Code incorporated by the owner (proposal (section 5 of `docs/engineering/proposals/task-2.04-proposal.md`) to `user/services.py`, `user/views.py` and `app_settings/urls.py`. The proposal file is removed on completion.

### Decisions

| ID | Decision (approved) |
|---|---|
| K1 | `POST /api/v1/auth/logout/` (name `auth-logout`) returns `204` with no body. |
| K2 | Logout ends only the current session. Other sessions of the same user stay valid. |
| K3 | Anonymous, repeated, forged, replayed and expired logout all return the same `204`. The response never reveals whether a session existed. |
| K4 | Logout uses Django's `logout()`: it deletes the session row and clears the session cookie. It also deletes the row named by the cookie, because Django skips expired rows (option B, approved 2026-12-07). |
| K5 | `csrf_protect` also covers anonymous logout, so a tokenless anonymous `POST` returns `403`. Same rule as login (L6) and registration (D2). The SPA must hold a CSRF cookie before logout. |

### Tests

`user/tests/test_logout.py`: 17 tests, written red before the code (16 fail on the missing route, 1 on the missing import). Shared fixtures are in `user/tests/conftest.py` and the shared helpers in `user/tests/helpers.py`. Full suite at completion (with 2.05 and 2.06): 397 passed, 1 skipped, coverage 100%.

## Task 2.05 — Password management

**Approved by the project owner on 2026-12-07, all recommended answers (O1 to O5) accepted.** Status: Completed (see `docs/engineering/task-status.md`). Code incorporated by the owner (proposal (section 5 of `docs/engineering/proposals/task-2.05-proposal.md`) to `user/services.py`, `user/serializers.py`, `user/throttles.py`, `user/views.py`, `app_settings/urls.py` and `app_settings/settings/base.py`. The proposal file is removed on completion.

### Decisions

| ID | Decision (approved) |
|---|---|
| P1 | `POST /api/v1/auth/password/change/` (name `auth-password-change`). Requires a session. Body `current_password`, `new_password`. Returns `204`. Wrong current password returns `400` with `invalid_current_password`. `update_session_auth_hash` keeps the current session and ends the others. |
| P2 | New passwords use `AUTH_PASSWORD_VALIDATORS` through one helper, `check_password_rules`, shared by registration, change and reset. Failures return `400` with `{"new_password": [...]}` (`{"password": [...]}` for registration, unchanged). |
| P3 | Throttles `5/min`: `password_change` per user, `password_reset` and `password_reset_confirm` per IP. The IP key logic is shared with login through `IpScopedRateThrottle`. |
| P4 | `POST /api/v1/auth/password/reset/` (name `auth-password-reset`). Anonymous. Returns `202` with no body for every well-formed email. Email is sent only to active accounts. Unknown and deactivated accounts get the same response. |
| P5 | Token from Django's `default_token_generator`, bound to the password hash. Lifetime `PASSWORD_RESET_TIMEOUT = 3600` (one hour). Differs from Amos's 10-minute pattern, on purpose (O2). |
| P6 | A reset does not sign the user in. |
| P7 | After a reset, every session of the user is invalid (session auth hash changes with the password). |
| P8 | `POST /api/v1/auth/password/reset/confirm/` (name `auth-password-reset-confirm`). Body `uid`, `token`, `new_password`. Returns `204`. `uid` is the URL-safe base64 of `public_id`, not the pk. Every invalid link returns `400` with `invalid_reset_link` and one message. A weak password returns `400` with `{"new_password": [...]}` and the token stays usable. |
| P9 | `csrf_protect` on the anonymous reset request and confirm (same rule as L6, D2, K5). |

Reset email link: `{FRONTEND_URL}/reset-password?uid={uid}&token={token}`. The email never contains the password or its hash.

### Owner decisions on the open items

| ID | Decision (approved) |
|---|---|
| O1 | Reset email is sent synchronously now. Celery is roadmap Task 11.03. The timing difference between known and unknown emails is recorded as an open risk. Revisit at Task 11.03 or 2.06. |
| O2 | Reset link lifetime one hour (`PASSWORD_RESET_TIMEOUT = 3600`). |
| O3 | `FRONTEND_URL` and `DEFAULT_FROM_EMAIL` keep local defaults in `base.py`. Production must set both. The SPA must implement the `/reset-password` route. |
| O4 | Throttle rate 5 per minute on each of the three endpoints. |
| O5 | Reset request returns `202`, empty body. |

### Tests

`user/tests/test_password_change.py` (14 cases) and `user/tests/test_password_reset.py` (34 cases), written red: 48 fail, each on a missing route, import or setting. `user/tests/test_logout.py` is refactored to the shared helpers in `user/tests/helpers.py` (assertions unchanged). Full suite at completion (with 2.04 and 2.06): 397 passed, 1 skipped, coverage 100%.

## Task 2.06 — Email verification

**Approved by the project owner on 2026-12-07, all recommended answers (V1 to V8) accepted.** Status: Completed (see `docs/engineering/task-status.md`). Code incorporated by the owner (proposal (section 5 of `docs/engineering/proposals/task-2.06-proposal.md`) to `user/models.py`, a new migration `user/migrations/0002_user_is_verified.py`, `app_settings/settings/base.py`, `user/emails.py`, `user/templates/email/verify_email.html`, `user/services.py`, `user/serializers.py`, `user/views.py` and `app_settings/urls.py`. The proposal file is removed on completion.

### Decisions

| ID | Decision (approved) |
|---|---|
| V1 | Verification does not gate login. An unverified account can still sign in. Login gating is a later decision, with the SPA flow. |
| V2 | Verified status is `User.is_verified` (BooleanField, default False). One migration, `0002_user_is_verified`. Rollback is `RemoveField`. Existing accounts become unverified. |
| V3 | Token is a signed value from `django.core.signing`, payload `{"pid": public_id}`, salt `user.email_verification`. The link carries `uid` and `token`. Single use through a conditional update. A reset token cannot verify an address. |
| V4 | Verification link lifetime is 24 hours (`EMAIL_VERIFICATION_TIMEOUT = 86400`). |
| V5 | Resend is for signed-in users only, `POST /api/v1/auth/email/verify/resend/`, returns `202`. A verified account gets `202` and no email. Throttle `3/min` per user. Older links stay valid until they expire. |
| V6 | Verify is `POST /api/v1/auth/email/verify/` (name `auth-email-verify`), anonymous, returns `204`, does not sign the user in. Every invalid link returns `400` with `invalid_verification_link`. `csrf_protect` on anonymous POST. Throttle `5/min` per IP. |
| V7 | A login does not invalidate a verification link. The token does not depend on `last_login`. |
| V8 | The verification email is sent synchronously, as in E5, from registration and from resend. A send failure is logged with the public id only and does not fail the request. Celery stays with Task 11.03, as decided in E7. |

### Tests

`user/tests/test_email_verification.py`: 30 tests. Written red: 27 fail, each on a missing field, setting, route or email; 3 guard tests pass on current behaviour (registration response shape, registration despite a failed send, unverified login). Full suite at completion: 397 passed, 1 skipped, 0 failed, coverage 100%.

### Test-support change

`user/tests/helpers.py` adds `REGISTER_URL`, `VERIFY_EMAIL_URL` and `RESEND_VERIFICATION_URL`. The link regex's token group takes everything up to whitespace, because signed tokens contain `:`. Reset tokens match as before.

## URL structure (approved 2026-12-07, U1 to U4 as recommended)

**Status:** Completed. Applied with the 2.06 change. Full suite: 397 passed, 1 skipped, coverage 100%. The proposal file is removed on completion.

### Decisions

| ID | Decision (approved) |
|---|---|
| U1 | Every API route is under `api/v1/`. Auth routes are `/api/v1/auth/...`. |
| U2 | Health routes (`/health/`, `/health/db/`) stay unversioned. Probes depend on them. |
| U3 | The auth segment is `auth/` below the version (`/api/v1/auth/login/`). |
| U4 | Schema and Swagger move to `/api/v1/schema/` and `/api/v1/schema/swagger-ui/`. |

Route names are unchanged (`auth-login`, `schema`, `swagger-ui`, and the rest), so reverse lookups are unaffected.

### Ownership

- `user/urls.py` owns the auth routes, mounted by the root under `api/v1/`.
- `core/urls.py` owns health and schema.
- `app_settings/urls.py` holds no route definitions. It only includes `core.urls` at `""` and `user.urls` at `api/v1/`.

### Test changes

- `user/tests/helpers.py` and the auth test files use `/api/v1/auth/` paths.
- `core/tests/test_project_bootstrap.py` expects `reverse("schema") == "/api/v1/schema/"`.
- `test_swagger_routes_are_absent_when_disabled` reads the route list from `core.urls`, not `app_settings.urls`. The approved proposal did not list this test. It was the one test that needed more than a path change. The assertions are unchanged.

## Task 2.07 — Account lifecycle

**Approved by the project owner on 2026-12-07 as recommended, with three adjustments:** the savepoint around the `update_profile` write, the admin self-skip in `deactivate_accounts`, and the `if keys:` guard in `_end_sessions_of`. Status: Completed (see `docs/engineering/task-status.md`). Code in commit 53d192c. The proposal file is removed on completion.

### Decisions

| ID | Decision (approved) |
|---|---|
| A1 | Suspension is deactivation: `is_active=False`. No status field, no migration. Membership suspension stays in Phase 3. |
| A2 | `deactivate_account(user)` sets `is_active=False` and ends every session logged in as that account. |
| A3 | Django's `ModelBackend` refuses an existing session for an inactive user. The session deletion in A2 is extra hygiene. Both are tested. |
| A4 | `activate_account(user)` sets `is_active=True`. No public route. Used by the admin actions `activate_accounts` and `deactivate_accounts`. Reactivation does not revive ended sessions. |
| A5 | `update_profile(user, *, email, current_password)` is a service. Order: active check, current password, normalise, same-address no-op, email-in-use check, update, clear `is_verified`, send verification to the new address. |
| A6 | Every authentication path refuses an inactive account with its existing answer. Paths that already pass are tested as guards. |
| A7 | The verification token names its address: payload `{"pid", "email"}`. `verify_email` refuses a token whose address is not the account's current address. Links issued before this change stop working. |
| Q2 | Django admin mount (`admin/`) deferred by the owner. A4 actions are not reachable until it is mounted. |
| Q4 | Old-address notice on email change deferred to a later task. |
| Q5 | Admin self-deactivation is skipped with a warning, tested. |

### Tests

`user/tests/test_account_lifecycle.py`. Full suite at completion: see `docs/engineering/task-status.md`.

## Task 2.08 — Authentication APIs

**Approved by the project owner on 2026-12-07 with Q1 to Q3 as recommended.** The owner reported the code and tests passing. `docs/engineering/task-status.md` still shows "Approved for manual incorporation", so the status is open. The proposal file stays until that status is confirmed Completed.

### Decisions

| ID | Decision (approved) |
|---|---|
| C1 | `GET /api/v1/auth/csrf/` (name `auth-csrf`). Anonymous. Sets the `csrftoken` cookie, returns `204`. `GET` only. |
| M1 | `GET /api/v1/auth/me/` (name `auth-me`). Requires a session. Returns `{"email", "public_id", "is_verified"}`. No password or privilege fields. Anonymous, deactivated and expired-session calls return `403`. |
| M2 | `PATCH /api/v1/auth/me/`. Body `email` and `current_password`. Calls `update_profile` (2.07). Errors: `invalid_current_password`, `email_in_use`, `account_inactive`, serializer field errors. |
| M3 | Only `email` changes through this route. Password changes stay on `password/change/`. Unknown keys are ignored. |
| M4 | `PATCH` is throttled with scope `password_change` (5 per minute per account). `GET` is not throttled. |
| M5 | An email change does not end the session. A real change clears `is_verified` and sends one link to the new address. |
| M6 | The profile serializer extends `AccountSerializer` (2.03) with `is_verified`. |
| R1 | Response envelope stays `{"detail", "code"}` for Phase 2. |
| R2 | Unauthenticated status stays `403`. |
| Q1 | No refresh endpoint. Sliding renewal (2.01) covers the session. `GET /auth/me/` is the SPA's session check. The roadmap's "Refresh" item is therefore not built. |
| Q2 | Keep `{"detail", "code"}` (R1). |
| Q3 | `PATCH /auth/me/` shares the `password_change` throttle budget. |

## Task 2.09 — Google sign-in

**Approved by the project owner on 2026-12-07 with DEP-1 (`google-auth` and `requests`), STRUCT-1, G1 to G12, and three adjustments.** Status: Ready for verification (see `docs/engineering/task-status.md`). The proposal file stays until the status is confirmed Completed.

### Decisions

| ID | Decision (approved) |
|---|---|
| G1 | `POST /api/v1/auth/google/` (name `auth-google`). Body `{"id_token"}`. Anonymous. `csrf_protect` on POST. Success returns `200` with `AccountSerializer`. |
| G2 | Verification with `google.oauth2.id_token.verify_oauth2_token`, audience `settings.GOOGLE_CLIENT_ID`. A bad signature, audience or expiry is refused. `TransportError` returns `503`. |
| G3 | The service also requires `email_verified is True` and an issuer of `accounts.google.com` or `https://accounts.google.com`. |
| G4 | Empty `GOOGLE_CLIENT_ID` returns `503` (`google_sign_in_unavailable`) before any token is checked. The client ID is configuration, not a secret. |
| G5 | Linking by `(provider="google", uid=sub)`. No automatic link to an existing password account with the same email: refused with `google_account_not_linked` (`400`). |
| G6 | A linked inactive account is refused with `account_inactive` (`403`). |
| G7 | Session via `start_session`, extracted from `login_user` and shared with it. |
| G8 | Each attempt writes one `AuditEvent` (`auth.google_sign_in`, `success` or `failure`, reason is the error code only). The token and claims are never stored. |
| G9 | Shares the `login` throttle (5 per minute per IP) with password login. |
| G10 | The token and claims are never logged. |
| G11 | Error messages are generic and do not echo the token or claims. |
| G12 | No append-only enforcement in this task. Recorded as a follow-up. |

### Implementation notes

- Migrations `accounts/0001_initial` and `audit/0001_initial` were generated and reviewed, then committed.
- Tests: `user/tests/test_google_sign_in.py` (23 tests). Full suite: 469 passed, 0 skipped, coverage 100%.
- Production needs `GOOGLE_CLIENT_ID` set. Without it the endpoint returns 503.
- Merged to `main` through PR #11 and to `dev` through PR #13.
