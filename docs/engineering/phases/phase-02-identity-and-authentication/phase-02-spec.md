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

**Approved by the project owner on 2026-12-07, decisions K1 to K5 as recommended.** Status: Approved for manual incorporation (see `docs/engineering/task-status.md`). The owner applies the code in the proposal (section 5 of `docs/engineering/proposals/task-2.04-proposal.md`) to `user/services.py`, `user/views.py` and `app_settings/urls.py`. The proposal file is removed after the owner confirms.

### Decisions

| ID | Decision (approved) |
|---|---|
| K1 | `POST /api/auth/logout/` (name `auth-logout`) returns `204` with no body. |
| K2 | Logout ends only the current session. Other sessions of the same user stay valid. |
| K3 | Anonymous, repeated, forged, replayed and expired logout all return the same `204`. The response never reveals whether a session existed. |
| K4 | Logout uses Django's `logout()`: it deletes the session row and clears the session cookie. It also deletes the row named by the cookie, because Django skips expired rows (option B, approved 2026-12-07). |
| K5 | `csrf_protect` also covers anonymous logout, so a tokenless anonymous `POST` returns `403`. Same rule as login (L6) and registration (D2). The SPA must hold a CSRF cookie before logout. |

### Tests

`user/tests/test_logout.py`: 17 tests, written red before the code (16 fail on the missing route, 1 on the missing import). Shared fixtures are in `user/tests/conftest.py` and the shared helpers in `user/tests/helpers.py`. Expected full-suite result after incorporation is for the owner to report (CLAUDE.md section 4, step 8).

## Task 2.05 — Password management

**Approved by the project owner on 2026-12-07, all recommended answers (O1 to O5) accepted.** Status: Approved for manual incorporation (see `docs/engineering/task-status.md`). The owner applies the code in the proposal (section 5 of `docs/engineering/proposals/task-2.05-proposal.md`) to `user/services.py`, `user/serializers.py`, `user/throttles.py`, `user/views.py`, `app_settings/urls.py` and `app_settings/settings/base.py`. The proposal file is removed after the owner confirms.

### Decisions

| ID | Decision (approved) |
|---|---|
| P1 | `POST /api/auth/password/change/` (name `auth-password-change`). Requires a session. Body `current_password`, `new_password`. Returns `204`. Wrong current password returns `400` with `invalid_current_password`. `update_session_auth_hash` keeps the current session and ends the others. |
| P2 | New passwords use `AUTH_PASSWORD_VALIDATORS` through one helper, `check_password_rules`, shared by registration, change and reset. Failures return `400` with `{"new_password": [...]}` (`{"password": [...]}` for registration, unchanged). |
| P3 | Throttles `5/min`: `password_change` per user, `password_reset` and `password_reset_confirm` per IP. The IP key logic is shared with login through `IpScopedRateThrottle`. |
| P4 | `POST /api/auth/password/reset/` (name `auth-password-reset`). Anonymous. Returns `202` with no body for every well-formed email. Email is sent only to active accounts. Unknown and deactivated accounts get the same response. |
| P5 | Token from Django's `default_token_generator`, bound to the password hash. Lifetime `PASSWORD_RESET_TIMEOUT = 3600` (one hour). Differs from Amos's 10-minute pattern, on purpose (O2). |
| P6 | A reset does not sign the user in. |
| P7 | After a reset, every session of the user is invalid (session auth hash changes with the password). |
| P8 | `POST /api/auth/password/reset/confirm/` (name `auth-password-reset-confirm`). Body `uid`, `token`, `new_password`. Returns `204`. `uid` is the URL-safe base64 of `public_id`, not the pk. Every invalid link returns `400` with `invalid_reset_link` and one message. A weak password returns `400` with `{"new_password": [...]}` and the token stays usable. |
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

`user/tests/test_password_change.py` (14 cases) and `user/tests/test_password_reset.py` (34 cases), written red: 48 fail, each on a missing route, import or setting. `user/tests/test_logout.py` is refactored to the shared helpers in `user/tests/helpers.py` (assertions unchanged). Expected full-suite result after incorporation: 347 passed, 1 skipped, coverage 100%. The owner reports the actual result (CLAUDE.md section 4, step 8).
