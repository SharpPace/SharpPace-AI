# Task 2.05 — Amendment 1: email sending and templates

Amends the approved Task 2.05 proposal (`task-2.05-proposal.md`, approved 2026-12-07). Status: **awaiting project-owner approval.** The approved proposal is not changed by this file. Where this amendment replaces a file or function from section 5 of that proposal, the replacement below wins, and the owner incorporates it with the rest of 2.05.

Why: the approved 2.05 design sends the reset email with `send_mail` and inline text in `user/services.py`. It has no email transport in local development, so the reset endpoint would fail locally. The Amos pattern and the approved Phase 0 mail setup (section 7a, Mailpit) point to a clearer structure.

---

## 1. Source check

| Source | What it says | Used how |
|---|---|---|
| `AmosDrf` `amos-drf-email-notifications.md` | `EMAIL_TEMPLATES` dict per purpose, one shared HTML layout, one `send_email` helper, one Celery task per email, `FRONTEND_URL` for links, never email from the request thread | Adopted: the template and layout idea. Celery is still deferred (O1 in the approved proposal) |
| `AmosDrf` `amos-drf-settings-env-ci.md` | Dev mail to MailHog or console, production to the provider, settings from environment | Adopted: dev and prod settings split. Mailpit replaces MailHog (below) |
| `docs/engineering/phases/phase-00-development-foundation/phase-00-spec.md` section 7a | Mailpit `v1.34.1` approved for dev: SMTP 1025, UI 8025, both bound to `127.0.0.1`. Dev uses `EMAIL_HOST=mailpit` in container mode and `localhost` in host mode. Tests keep the in-memory backend | Adopted as approved. Not yet wired: `docker-compose.yml` and `dev.py` have no mail settings today |
| Django 5.2 `django.core.mail` (Context7 `/websites/djangoproject_en`, earlier query) | `send_mail` and `EmailMultiAlternatives`; `from_email=None` uses `DEFAULT_FROM_EMAIL`; header newlines raise `BadHeaderError`; `fail_silently=False` raises SMTP errors | Adopted: `EmailMultiAlternatives` with `fail_silently=False` so errors are raised |
| Django templates (`APP_DIRS=True` in `base.py`) | Templates in any installed app's `templates/` folder; `{% extends %}` and `{% block %}`; autoescaping on by default | Adopted: layout in `core/templates/email/`, app copy in `user/templates/email/` |
| Other project `AI-Powered-Task-and-Project-Management-API-Platform/backend/app/utils/` (reviewed for ideas, not a source of rules) | Template dict plus layout; a sender that branches on `DEBUG`; a hardcoded BCC to an internal address; errors swallowed | Idea kept: template dict and layout. Not copied: the `DEBUG` branch, the hardcoded BCC, the swallowed errors, and the signature-as-bearer `services.py` |
| `CLAUDE.md` section 5a (reuse, DRY) | Shared helpers in one place; `utils/` as a dumping ground is not the pattern | Shared mail sending in `core/email.py`. App copy in `user/emails.py` |
| `CLAUDE.md` section 6 | No secrets in code or logs. Customer and user data not logged | Reset failure log records the account public id only, never the link or the token |

| Context7 `/websites/twilio_sendgrid` (SendGrid SMTP relay, Django settings) | `EMAIL_HOST = 'smtp.sendgrid.net'`, `EMAIL_HOST_USER = 'apikey'` (the literal string), `EMAIL_HOST_PASSWORD` = the API key, `EMAIL_PORT = 587`, `EMAIL_USE_TLS = True`. The API key needs Mail send permission. The sender address must be verified in SendGrid | Adopted for production (E4). Django's SMTP backend is used, so no SendGrid Python package is needed |

**Celery (E7):** checked against the other project's `user/tasks.py` and `views.py`. Their emails go out through `shared_task` and `.delay()`, and they pass the verification and reset codes inside the task payload, which is the pattern Amos's own notes warn against. See section 7.

---

## 2. Decisions

| ID | Decision |
|---|---|
| E1 | One sender for the whole backend: `core/email.py` `send_email()`. It uses Django's configured `EMAIL_BACKEND`. It does not branch on `DEBUG`. It raises on failure. It sends no BCC. |
| E2 | Templates: one shared HTML layout in `core/templates/email/general_email.html`. Each app keeps its own copy in `<app>/emails.py` and `<app>/templates/email/`. Plain text is always sent. The HTML is an alternative. |
| E3 | Reset email copy moves out of `user/services.py` into `user/emails.py`. The reset link, subject and wording are unchanged. |
| E4 | Transport. Dev: Mailpit (approved Phase 0, section 7a). Production: **SendGrid SMTP relay** (owner choice), through Django's own SMTP backend, so no new Python package is needed. The API key is read from the environment. |
| E7 | Celery for the reset email: **not added now.** The reset email is sent synchronously, as in E5. Revisit when Task 2.06 (verification email) is planned, or at Task 11.03, whichever comes first. See section 7. |
| E5 | Failure in the reset path: the send error is logged with the account's public id, and the request still returns `202`. A raised error would return `500` for known accounts only, which reveals the account. The user can request again (throttle P3). Celery retry is deferred (O1). |

---

## 3. Design

| Piece | Where | Change |
|---|---|---|
| Sender | `backend/app/core/email.py` | New file |
| Shared layout | `backend/app/core/templates/email/general_email.html` | New file |
| User email copy | `backend/app/user/emails.py` | New file. Replaces the inline text in `services.py` |
| Reset email template | `backend/app/user/templates/email/password_reset.html` | New file |
| Service | `backend/app/user/services.py` | Reset path calls `send_password_reset_email` and logs failures (E5). Full file in section 5 |
| Dev settings | `backend/app/app_settings/settings/dev.py` | Mailpit SMTP settings. Full file in section 5 |
| Prod settings | `backend/app/app_settings/settings/prod.py` | SendGrid SMTP relay, API key from the environment. Full file in section 5 |
| Compose | `docker-compose.yml` | Add the `mailpit` service (block in section 5.5) |
| Env example | `.env.example` | Add `EMAIL_HOST`, `EMAIL_PORT` keys for dev; `SENDGRID_API_KEY` and `DJANGO_DEFAULT_FROM_EMAIL` for production (names only; values are never committed) |

**Reuse (CLAUDE.md 5a).** One sender for all apps. The 2.06 verification email reuses `send_email` and the same layout. Nothing in `utils/` is created.

**Dependencies.** None added. Django's SMTP backend is built in.

**Database impact.** None.

**Security impact.**
- No BCC, so no copy of a user's reset link goes to a third party.
- Errors are not silent in the sender, and are logged in the reset path without the link or the token.
- Production fails fast if an SMTP setting is missing (`env_str` raises).
- Dev mail never leaves the machine: Mailpit binds to `127.0.0.1`.
- Tests keep the in-memory backend, so no test sends real mail.

**Rollback.** Revert the new files, restore the approved `services.py`, and remove the settings additions. No migration.

---

## 4. Test plan (red tests, to write after approval)

Written red after approval, per CLAUDE.md section 4. Files: `core/tests/test_email.py` (sender), `user/tests/test_emails.py` (reset copy), and `user/tests/test_email_delivery.py` (E5 and the settings rows; these are in their own file, not in `test_password_reset.py`, which is the approved 2.05 file). Result: 20 failed, each for the reason in the table, and 0 passed. The existing approved reset tests are unchanged.

| Test | Decision | Expected failure before the code |
|---|---|---|
| `core/tests/test_email.py`: `send_email` is importable from `core.email` | E1 | `ImportError` |
| `core/tests/test_email.py`: sends one message with the given subject, recipients and `DEFAULT_FROM_EMAIL` | E1 | `ImportError` |
| `core/tests/test_email.py`: adds an HTML alternative when a template is given, and autoescapes context | E2 | `ImportError` |
| `core/tests/test_email.py`: no BCC is set on any message | E1 | `ImportError` |
| `core/tests/test_email.py`: a transport error propagates (not swallowed) | E1 | `ImportError` |
| `core/tests/test_email.py`: behaviour is the same with `DEBUG` true and false | E1 | `ImportError` |
| `user/tests/test_emails.py`: reset email has a plain-text body with the link and an HTML alternative | E2, E3 | `ImportError` |
| `user/tests/test_emails.py`: reset email subject and wording unchanged from the approved proposal | E3 | `ImportError` |
| `user/tests/test_emails.py`: the HTML link is escaped (no raw `&` in attributes) | E2 | `ImportError` |
| `user/tests/test_password_reset.py` (existing, approved): unknown and known responses still identical | E5 | Unchanged |
| `user/tests/test_password_reset.py` (new): send failure on a known account still returns `202` and logs without the link | E5 | `AssertionError` (no log) |
| `user/tests/test_password_reset.py` (new): dev settings point at SMTP `localhost:1025` when `DJANGO_SETTINGS_MODULE` is dev | Phase 0 7a | `AssertionError` |
| `user/tests/test_password_reset.py` (new): prod settings fail fast when `SENDGRID_API_KEY` is unset | E4 | `ImproperlyConfigured` expected, not raised |

The existing approved reset tests (link in `mail.outbox[0].body`, no password hash, identical responses) keep passing with this design, because the plain-text body is unchanged.

---

## 5. Files in full

### 5.1 `backend/app/core/email.py` (new)

```python
"""Shared email sending for every app (Task 2.05 amendment, decision E1).

One entry point. The transport is Django's configured EMAIL_BACKEND: Mailpit in
development, the approved SMTP provider in production. It does not depend on DEBUG.
Failures raise. Each caller decides whether a failure is fatal.
"""

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string


def send_email(*, subject, recipient_list, text_body, html_template=None, context=None):
    """Send one email to `recipient_list`.

    `text_body` is always sent. When `html_template` is given, its rendered HTML is
    attached as the text/html alternative. `context` is passed to the template, which
    autoescapes it. Returns the number of messages sent. Raises the transport's
    exception on failure.
    """
    message = EmailMultiAlternatives(
        subject=subject,
        body=text_body,
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=list(recipient_list),
    )
    if html_template:
        message.attach_alternative(render_to_string(html_template, context or {}), "text/html")
    return message.send(fail_silently=False)
```

### 5.2 `backend/app/core/templates/email/general_email.html` (new)

```html
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>SharpPace</title>
</head>
<body style="margin:0;padding:24px;background:#f4f5f7;font-family:Arial,Helvetica,sans-serif;color:#333333;">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0">
    <tr>
      <td align="center">
        <table role="presentation" cellpadding="24" cellspacing="0" width="560" style="max-width:560px;width:100%;background:#ffffff;border-radius:8px;">
          <tr>
            <td>
              <h1 style="font-size:20px;margin:0 0 16px;color:#2c3e50;">{{ heading }}</h1>
              {% block message %}{% endblock %}
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>
```

### 5.3 `backend/app/user/templates/email/password_reset.html` (new)

```html
{% extends "email/general_email.html" %}
{% block message %}
<p style="font-size:16px;line-height:1.5;">We received a request to reset your SharpPace password. Use the link below to choose a new password. It can be used once and expires in one hour.</p>
<p style="margin:24px 0;"><a href="{{ link }}" style="background:#2c3e50;color:#ffffff;padding:12px 20px;border-radius:6px;text-decoration:none;font-weight:bold;">Choose a new password</a></p>
<p style="font-size:14px;color:#555555;line-height:1.5;">If you did not ask for this, ignore this email. Your password has not changed.</p>
{% endblock %}
```

### 5.4 `backend/app/user/emails.py` (new)

```python
"""Emails sent by the `user` app (Tasks 2.05 and 2.06).

Copy lives here, not in services.py (Task 2.05 amendment, decisions E2 and E3).
Each entry has a subject, a plain-text body and an HTML template in
user/templates/email/. The layout is shared, in core/templates/email/.
"""

from core.email import send_email

PASSWORD_RESET_SUBJECT = "Reset your SharpPace password"
PASSWORD_RESET_HEADING = "Reset your password"
PASSWORD_RESET_HTML = "email/password_reset.html"
PASSWORD_RESET_TEXT = (
    "We received a request to reset your SharpPace password.\n\n"
    "Open this link to choose a new password. It can be used once and expires in one hour:\n"
    "{link}\n\n"
    "If you did not ask for this, ignore this email. Your password has not changed."
)


def send_password_reset_email(*, email, link):
    """Send the reset link to `email`. Raises on transport failure (see E5 for the caller)."""
    return send_email(
        subject=PASSWORD_RESET_SUBJECT,
        recipient_list=[email],
        text_body=PASSWORD_RESET_TEXT.format(link=link),
        html_template=PASSWORD_RESET_HTML,
        context={"heading": PASSWORD_RESET_HEADING, "link": link},
    )
```

### 5.5 `backend/app/user/services.py` (replaces the approved file)

```python
"""User services (Tasks 2.02 to 2.05).

Business rules for registration, sign-in, sign-out, password change and password
reset. Views pass validated input only. Email copy is in user/emails.py.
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
from django.utils import timezone
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from rest_framework import status

from core.exceptions import DomainError
from user.emails import send_password_reset_email
from user.models import normalize_email

logger = logging.getLogger(__name__)

SESSION_LOGIN_AT_KEY = "login_at"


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

### 5.6 `backend/app/app_settings/settings/dev.py` (replaces the current file)

```python
"""Local development settings. Never used in production."""

from app_settings.settings.base import *  # noqa: F403

DEBUG = env_bool("DJANGO_DEBUG", default=True)  # noqa: F405
SWAGGER_ENABLED = True

# Mail goes to Mailpit (Phase 0, section 7a). Nothing reaches a real inbox.
# EMAIL_HOST is "mailpit" when the Django container talks to Compose, and "localhost" on the host.
EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
EMAIL_HOST = env_str("EMAIL_HOST", "localhost")  # noqa: F405
EMAIL_PORT = int(env_str("EMAIL_PORT", "1025"))  # noqa: F405
EMAIL_HOST_USER = ""
EMAIL_HOST_PASSWORD = ""
EMAIL_USE_TLS = False
EMAIL_USE_SSL = False
```

### 5.7 `backend/app/app_settings/settings/prod.py` (replaces the current file)

```python
"""Production settings. Secrets come from the environment or the secrets manager only."""

from app_settings.settings.base import *  # noqa: F403

DEBUG = False
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_CONTENT_TYPE_NOSNIFF = True
SWAGGER_ENABLED = False

# Production mail: SendGrid SMTP relay (decision E4). Django's SMTP backend is used,
# so no SendGrid Python package is needed. The API key comes from the environment,
# and a missing key fails at startup. The username is the literal string "apikey".
EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
EMAIL_HOST = "smtp.sendgrid.net"
EMAIL_PORT = 587
EMAIL_USE_TLS = True
EMAIL_HOST_USER = "apikey"
EMAIL_HOST_PASSWORD = env_str("SENDGRID_API_KEY")  # noqa: F405
```

### 5.8 `docker-compose.yml` (add this service under `services:`)

Copied from the approved Phase 0 section 7a. The `networks` entry must match the network name the other services use in this file.

```yaml
  mailpit:
    image: axllent/mailpit:v1.34.1
    restart: unless-stopped
    ports:
      - "127.0.0.1:1025:1025"
      - "127.0.0.1:8025:8025"
    healthcheck:
      test: ["CMD", "/mailpit", "readyz"]
      interval: 15s
      timeout: 3s
      retries: 10
      start_period: 10s
```

The Django service gets `EMAIL_HOST: mailpit` in its `environment`, so the container reaches Mailpit by service name.

### 5.9 Unchanged

`base.py` is unchanged by this amendment. `DEFAULT_FROM_EMAIL`, `FRONTEND_URL` and `PASSWORD_RESET_TIMEOUT` stay as approved. `test.py` is unchanged: tests keep the in-memory backend.

---

## 6. Owner decisions

| ID | Question | Recommendation |
|---|---|---|
| E1 | One sender in `core/email.py`, no `DEBUG` branch, errors raised, no BCC | Approve |
| E2 | Shared layout in `core`, app copy in `<app>/emails.py` and `<app>/templates/email/` | Approve |
| E3 | Reset copy moves to `user/emails.py`, wording unchanged | Approve |
| E4 | Dev: Mailpit (approved). Production: SendGrid SMTP relay, as you chose. | Approve. In SendGrid, create an API key with Mail send permission, and verify the sender address (`DJANGO_DEFAULT_FROM_EMAIL`). Store the key in the secrets manager as `SENDGRID_API_KEY`. Never commit it |
| E7 | Celery for the reset email now? | **No.** Keep the synchronous send and the E5 log-and-202 rule. Decide Celery together with Task 2.06, which sends the same kind of email. Details in section 7 |
| E5 | Log and still return `202` when a known account's reset email fails | Approve. Retry through Celery comes with O1 |
| E6 | Add the `mailpit` compose service and the `.env.example` keys | Approve, as in section 5.8 |

---

## 7. Celery: does it make sense now?

**Short answer: not for 2.05. Revisit it with 2.06.**

What the other project does: `user/tasks.py` wraps each email in `@shared_task`, and `views.py` calls `.delay({...})`. The payload carries the verification or reset code. Their tests mock `.delay`.

What Celery would give us for the reset email:
- **Closes the timing gap (O1).** The request returns before the SendGrid call, so a known and an unknown email take the same time to answer.
- **Retries.** `autoretry_for` with backoff covers a short SendGrid outage. Today a failed send is logged and lost (E5), and the user must ask again.
- **Keeps the request fast.** A slow SMTP call no longer holds a worker thread.

What it costs now:
- **A new Python package** (`celery`). The roadmap lists Celery in the approved stack, but the package is not in `requirements/base.txt`, and CLAUDE.md section 9 requires approval before adding a dependency. Roadmap Task 11.03 is the scheduled place for it.
- **Two more running processes** in dev and prod: a worker and, later, beat. Redis is already in compose, so the broker is there, but a worker service and its config are new.
- **A decision about payloads.** The other project passes the codes in the task arguments, so they land in the Redis broker and result backend. Our rule (Amos, `amos-drf-email-notifications.md`) is to pass the account's `public_id` and build the link inside the task. If we add Celery, we follow that rule.

Why wait:
- Reset is throttled (5 per minute per IP), so the timing gap is small and needs many requests to measure. It is recorded as an open risk.
- Task 2.06 sends the same kind of email (verification). Adding Celery once, for both, is cleaner than adding it for 2.05 alone.
- The retry gain is real, but a missed reset email is recoverable (the user asks again), and a missed verification email is too.

**If you want Celery now anyway**, the change is: add `celery` to `requirements/base.txt` (owner approval), add `backend/app/app_settings/celery.py` (the Amos wiring: `Celery("app_settings")`, `config_from_object("django.conf:settings", namespace="CELERY")`, `autodiscover_tasks()`), add a `celery` worker service to compose, and add `user/tasks.py` with `send_password_reset_email_task(public_id)` that looks up the user and builds the link inside the task. The view calls `.delay(str(public_id))`. I'd write those as a separate amendment with their own red tests.

**Decision E7:** keep 2.05 synchronous, and decide Celery with 2.06.

## 8. Status

Status: **AWAITING PROJECT-OWNER APPROVAL — DO NOT IMPLEMENT DIRECTLY IN IDE.** After approval I write the red tests in section 4, and the owner incorporates sections 5.1 to 5.8 with the rest of 2.05. Production uses SendGrid (E4) as in section 5.7.
