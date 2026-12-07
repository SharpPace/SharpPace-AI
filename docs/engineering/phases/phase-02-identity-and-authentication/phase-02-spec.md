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
