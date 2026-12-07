# Task 2.07 — Account lifecycle: proposal

**Status:** Awaiting project-owner approval. Do not implement directly in the IDE.
**Phase:** 2 (Identity and authentication). **Branch:** `task/2.07-account-lifecycle`, stacked on `task/2.06-email-verification` (PR #10 is not merged, so this branch carries 2.04, 2.05 and 2.06).
**Roadmap scope (`PHASE-02.md`, Task 2.07):** account activation, deactivation, suspension where required, profile updates, account status validation. The phase spec (`phase-02-spec.md`, Task 2.01 table) also assigns "Deactivated user cannot use an existing session" to 2.07.

## 1. Current state (read from the repo)

- `User.is_active` (BooleanField, default True) exists in `user/models.py`. It is the only account status. There is no suspended state.
- `ModelBackend` refuses inactive users (`user_can_authenticate()` returns False), so `authenticate()` returns None and `get_user()` returns None for them (Django 5.2 docs, checked through Context7 in section 6).
- Inactive accounts are already refused on login (L2), password reset request (P4), password reset confirm (P8), email verification (V6), and resend (V5, through `IsAuthenticated`). No code change is needed for those paths.
- No code deactivates an account, activates one, or changes an email address. No profile endpoint exists. Profile retrieval and update are Task 2.08 in the roadmap.
- `user/admin.py` registers `UserAdmin` with no actions. `app_settings/urls.py` does not mount the Django admin, so admin actions are reachable only after the admin is mounted (see open decision Q2).

## 2. Decisions proposed

| ID | Proposal | Recommendation reason |
|---|---|---|
| A1 | Suspension is deactivation. No new status field and no migration. `is_active=False` means suspended. Membership suspension stays in Phase 3 (`database-erd-logical.md`, `members.suspend`). | One status is enough for the account level. A second field would need a migration and rules nobody has asked for. |
| A2 | `deactivate_account(user)` sets `is_active=False` and ends every session that is logged in as the account. | Ending sessions now means the database holds no live row for a deactivated user. |
| A3 | Refusal of an existing session comes from Django (`ModelBackend`). The session row deletion in A2 is extra hygiene. Both are tested. | Django 5.2 `get_user()` returns AnonymousUser for inactive users, so the first line of defence already exists. |
| A4 | `activate_account(user)` sets `is_active=True`. It has no public route. It is used by two Django admin actions, `activate_accounts` and `deactivate_accounts`. Reactivation does not revive sessions ended by A2. | Only staff should reactivate accounts. An admin action gives that without a public endpoint. |
| A5 | `update_profile(user, *, email, current_password)` is a service in 2.07. Order: active check, current password, normalize, same-address no-op, email-in-use check, update, clear `is_verified`, send verification to the new address. The HTTP endpoint and serializer are Task 2.08. | Email is the reset and verification channel, so changing it needs the password. Keeping the endpoint in 2.08 follows the roadmap split. |
| A6 | Every authentication path refuses an inactive account with its existing answer. Tests for paths that already pass are marked "guard". | Status validation is a rule across the API, so it is checked per path, not assumed. |
| A7 | The verification token names the address it was sent to. Payload becomes `{"pid": ..., "email": ...}`. `verify_email` refuses a token whose address is not the account's current address. | Without this, a link sent to the old address verifies the new address. This changes 2.06 code (see section 5 and Q3). |

## 3. Owner questions (answer before implementation)

| ID | Question | Recommended answer |
|---|---|---|
| Q1 | Accept A1 to A7 as recommended? | Yes |
| Q2 | Mount the Django admin (`admin/`) in `app_settings/urls.py` so the A4 actions can be used? Mounting is a route change, outside 2.07 tests. | Yes, in 2.07, on a staging check only. It is needed for A4 to be usable. If you prefer to defer it, A4 still ships as tested service code. |
| Q3 | Accept A7, which changes the 2.06 token payload? Existing unexpired links from before this change stop working once the change is deployed. | Yes. The pilot has no live accounts with links out. |
| Q4 | On an email change, should the old address receive a notice? That needs a new template and copy. Not tested in this proposal. | Recommend yes in a later task, after 2.08. |
| Q5 | Should an admin be blocked from deactivating their own account in the admin action? Not in the tests. | Recommend yes. Add it in the implementation with a test. |

## 4. Files

Changed backend application code (owner applies, per CLAUDE.md section 4):

1. `backend/app/user/services.py` — full file below.
2. `backend/app/user/admin.py` — full file below.

No model, migration, serializer, view, URL, or setting changes. No new dependency.

Tests (this branch, already written and red): `backend/app/user/tests/test_account_lifecycle.py` (25 tests). The shared helpers in `user/tests/helpers.py` are unchanged.

### 4.1 `backend/app/user/services.py` (full file, proposed)

```python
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
from django.db import IntegrityError
from django.utils import timezone
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from rest_framework import status

from core.exceptions import DomainError
from user.emails import send_password_reset_email, send_verification_email
from user.models import normalize_email

logger = logging.getLogger(__name__)

SESSION_LOGIN_AT_KEY = "login_at"
EMAIL_VERIFICATION_SALT = "user.email_verification"  # separates these tokens from reset tokens (V3)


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
    Session.objects.filter(session_key__in=keys).delete()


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
    correct, and the address is not used by another account in any letter case.
    The address is normalized. An address equal to the current one is a no-op.

    A real change clears is_verified and sends the verification link to the new
    address only. The update is a conditional database write, so a race between
    two accounts taking the same address returns EmailInUseError, not a 500.
    """
    if not user.is_active:
        raise AccountInactiveError()
    if not user.check_password(current_password):
        raise InvalidCurrentPasswordError()
    new_email = normalize_email(email)
    if new_email == user.email:
        return user
    try:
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

### 4.2 `backend/app/user/admin.py` (full file, proposed)

```python
from django.contrib import admin

from user.models import User
from user.services import activate_account, deactivate_account


@admin.register(User)
class UserAdmin(admin.ModelAdmin):
    list_display = ("email", "is_active", "is_staff", "is_superuser", "created_at")
    list_filter = ("is_active", "is_staff", "is_superuser")
    search_fields = ("email",)
    ordering = ("email",)
    exclude = ("password",)
    readonly_fields = ("public_id", "last_login", "created_at", "updated_at")
    actions = ["activate_accounts", "deactivate_accounts"]

    def has_add_permission(self, request):
        # Accounts are created through createsuperuser, the manager, or invite
        # flows (Task 2.05 and later), never through the admin add form.
        return False

    @admin.action(description="Activate selected accounts")
    def activate_accounts(self, request, queryset):
        for user in queryset:
            activate_account(user)
        self.message_user(request, f"{queryset.count()} account(s) activated.")

    @admin.action(description="Deactivate selected accounts (ends their sessions)")
    def deactivate_accounts(self, request, queryset):
        for user in queryset:
            deactivate_account(user)
        self.message_user(request, f"{queryset.count()} account(s) deactivated.")
```

## 5. Consequences and changes to earlier work

- **Task 2.06 code changes (A7).** `_send_verification_email` adds `email` to the signed payload, and `verify_email` checks it. The 2.06 link format (`uid` and `token` in the URL) is unchanged. Existing unexpired links issued before this change stop working. Before implementation, run the full 2.06 suite (`user/tests/test_email_verification.py`). If a 2.06 test builds a token with only `pid` and expects success, that test is wrong for A7. Report it to the owner. Do not edit it silently.
- **Sessions.** Deactivation scans the session table, which is linear in the number of rows. This is accepted at pilot scale (same reason as `SESSION_SAVE_EVERY_REQUEST` in 2.01).
- **Race.** Email change is a single conditional update. The case-insensitive unique constraint (`user_email_ci_unique`) catches a race, which is mapped to `EmailInUseError`.
- **Reset links.** A reset link outstanding at the time of an email change still works if the password is unchanged. The link goes to the old address. This is the same exposure as before the change, and it is not changed here. Logged as an open observation, not a decision.
- **Scope boundary.** No HTTP profile endpoint in 2.07. Task 2.08 adds `GET` and `PATCH` profile routes and calls `update_profile`.
- **Admin routing.** The admin is not mounted (Q2). A4 is tested at the function level, so it does not depend on the route.

## 6. Sources consulted

| Source | What it says | Used how |
|---|---|---|
| Amos DRF `amos-drf-workflow-tdd.md` (amos-remote, AmosDrf) | Plan first, then red tests, then code; gates; stop on error. | Adopted: this proposal, red file, red table in section 7. |
| Amos DRF `amos-drf-test-matrix.md` (AmosDrf) | Lists case groups: model, service, auth flow, edge cases. | Adopted: test groups for deactivation, activation, profile update, admin. Test names differ from Amos's `CreateXTests` style. The project uses flat test functions (2.02 to 2.06). Kept the project style. |
| Amos DRF `amos-drf-auth-permissions.md` (AmosDrf) | Protected endpoints assert `401` in tests. | Not adopted. Approved decision R2 keeps `403` for `SessionAuthentication` (2.01). |
| Amos DRF `amos-drf-auth-permissions.md`, JWT variant | Inactive or unverified login is refused. | Not adopted as a gate. V1 keeps verification from gating login. A6 uses the existing refusal. |
| Amos DRF `amos-drf-auth-permissions.md`, "me" endpoint | `RetrieveUpdateAPIView` returns `request.user`. | Deferred to Task 2.08 (profile endpoints). Not in 2.07. |
| Amos DRF `amos-drf-recommendations.md` | Offers newer patterns as proposals only. | Not used in this task. |
| Context7, `/django/django` at 5.2 (Django 5.2.18 docs): `ModelBackend.user_can_authenticate()` | Returns False for `is_active=False`. | Adopted (A3). Relied on for the session refusal; the guard tests check it. |
| Context7, Django 5.2 `get_user(request)` | Returns AnonymousUser if no user is returned by the backend, or if the session auth hash does not validate. | Adopted (A3). Confirms that an existing session of a deactivated account is refused. |
| Project `phase-02-spec.md` (2.01 table) | "Deactivated user cannot use an existing session", assigned to 2.07. | Adopted. Test in section 7. |
| Project `PHASE-02.md`, Task 2.07 | Activation, deactivation, suspension where required, profile updates, status validation. | Adopted, with A1 (suspension = deactivation) and A5 (profile update in service form). |
| Project `database-erd-logical.md` | Membership states include `suspended`. | Kept for Phase 3 (A1). No account-level state added. |
| Project `CLAUDE.md` sections 4, 6, 9 | Propose before implementing. Tests first. No silent design change. Security checks. | Followed. A7 is raised as a recommendation, not applied. |

## 7. Test mapping

File: `backend/app/user/tests/test_account_lifecycle.py`. 25 tests. Status at the time of writing: 19 fail, 6 pass. The 6 passing tests are guards. They pass on the current code and must stay green.

| Test | Decision | Status |
|---|---|---|
| `test_deactivate_account_sets_is_active_false` | A2 | Red (ImportError `deactivate_account`) |
| `test_deactivate_account_deletes_that_accounts_sessions` | A2 | Red (ImportError) |
| `test_deactivate_account_keeps_other_accounts_sessions` | A2 | Red (ImportError) |
| `test_deactivate_account_is_idempotent` | A2 | Red (ImportError) |
| `test_deactivated_user_existing_session_is_refused_on_protected_endpoint` | A3 | Guard (passes) |
| `test_deactivated_user_existing_session_cannot_change_password` | A3, A6 | Guard (passes) |
| `test_deactivated_user_existing_session_cannot_resend_verification` | A3, A6 | Guard (passes) |
| `test_deactivated_user_login_is_refused_with_the_generic_answer` | A6, L2 | Guard (passes) |
| `test_activate_account_sets_is_active_true` | A4 | Red (ImportError `activate_account`) |
| `test_reactivated_account_can_log_in_again` | A4 | Red (ImportError) |
| `test_session_ended_by_deactivation_stays_ended_after_reactivation` | A2, A4 | Red (ImportError) |
| `test_update_email_requires_the_current_password` | A5 | Red (ImportError `update_profile`) |
| `test_update_email_normalizes_the_address` | A5 | Red (ImportError) |
| `test_update_email_clears_verified_status` | A5 | Red (ImportError) |
| `test_update_email_sends_verification_to_the_new_address_only` | A5 | Red (ImportError) |
| `test_update_email_keeps_the_current_session_valid` | A5 | Red (ImportError) |
| `test_update_email_rejects_an_address_in_use_in_any_case` | A5 | Red (ImportError `EmailInUseError`) |
| `test_case_only_change_keeps_verified_status_and_sends_nothing` | A5 | Red (ImportError) |
| `test_link_sent_before_an_email_change_is_refused` | A7 | Red (ImportError `update_profile`). Once `update_profile` exists, it stays red until A7 is coded. |
| `test_inactive_account_cannot_update_its_profile` | A5, A6 | Red (ImportError `AccountInactiveError`) |
| `test_verify_link_is_refused_after_the_account_is_deactivated` | A6, V6 | Guard (passes) |
| `test_reset_confirm_is_refused_after_the_account_is_deactivated` | A6, P8 | Guard (passes) |
| `test_user_admin_offers_activate_and_deactivate_actions` | A4 | Red (`actions` empty) |
| `test_admin_deactivate_action_deactivates_selected_accounts` | A4 | Red (no action method) |
| `test_admin_activate_action_activates_selected_accounts` | A4 | Red (no action method) |

Expected result after implementation: 25 passed, 0 failed, coverage at the project threshold (fail_under 80), with the full suite at 397 plus the new tests passing.

## 8. Security impact

- Email change needs the current password (A5). Without it, a stolen session could take over the account through the reset flow.
- The address is tested case-insensitively, so `BOB@example.com` cannot shadow `bob@example.com`.
- The address-in-use answer is a field error. It repeats the D1 trade-off accepted in 2.02 (account enumeration). It is reachable only with a valid session and the current password.
- Deactivation ends the sessions it can see (A2). Existing sessions are refused either way (A3).
- A7 stops a link from one address verifying another. It does not change the 24-hour lifetime (V4).
- No secret, token, or address is logged. The failure log in `_send_verification_email` names the public id only.

## 9. Dependencies and database impact

- No new dependency. No migration. No new setting.
- Reads: session table (A2). Writes: `user_user` (`is_active`, `email`, `is_verified`, `updated_at`), and `django_session` (deletions).

## 10. Test commands

Run the new file (red state, expected to fail):

```
.\scripts\run-backend-tests.ps1 user/tests/test_account_lifecycle.py -v --no-cov
```

Run the full suite after implementation (owner applies code first):

```
.\scripts\run-backend-tests.ps1
```

Lint (pinned ruff, from `backend/app/`): `uvx ruff@0.17.6 check .` and `uvx ruff@0.17.6 format --check .`. The 8 existing files flagged by `ruff format` (PR #10) are not part of this change.

---

AWAITING PROJECT-OWNER APPROVAL — DO NOT IMPLEMENT DIRECTLY IN IDE.
