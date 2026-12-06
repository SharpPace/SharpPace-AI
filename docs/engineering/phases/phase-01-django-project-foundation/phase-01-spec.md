# Phase 1 — Django project foundation: approved records

Scope and task list: `PHASE-01.md`. This file holds the approved records and decisions for Phase 1 tasks, in the same role `phase-00-spec.md` plays for Phase 0.

## Task 1.01 — Django project bootstrap

**Approved record (proposal revision 2, approved by the project owner):**

- The proposal file was removed after completion (owner request); this record is the approved reference.
- Layout: `backend/app/` is the Django project root (`manage.py`, `app_settings/`, `core/`, `requirements/`, `pyproject.toml`). `pyproject.toml` lives only in `backend/app/`.
- Settings package: `app_settings` with `base`, `dev`, `test`, and `prod`. Environment is read through `os.environ` helpers in `base.py`. No `python-decouple` or `python-dotenv`.
- Test runner: pytest with pytest-django. Lint: Ruff.
- Pinned dependencies: Django 5.2.20, djangorestframework 3.18.3, drf-spectacular 0.30.0, psycopg[binary] 3.3.9, pytest 8.4.2, pytest-django 4.14.0, pytest-cov 7.1.0, ruff 0.17.6. Python 3.12.10.
- Provisional authentication: `SessionAuthentication` only, until Task 2.01.
- Health endpoint: `GET /health/` returns `{"status": "ok"}` (JSON, read-only).
- Custom user app name: `user` (owner decision, to be applied in Task 1.04; `AUTH_USER_MODEL` will be `user.User`).
- Verification: `pytest core/tests/test_project_bootstrap.py` from `backend/app/` gives 29 collected, 29 passed, 0 failed, 0 skipped. The Compose stack builds and runs, and `/health/` returns HTTP 200.
- Compose Postgres host port is 5433, because the local PostgreSQL install holds 5432.
- Status: Verification passed (`docs/engineering/task-status.md`).

## Task 1.02 — Shared backend utilities

**Approved record (proposal removed from the working tree; last version in commit `d15b928`, owner decisions in its section 10):**

- Timestamp handling: Django `timezone.now()` with `USE_TZ = True` and `TIME_ZONE = "UTC"` in `base.py`. No wrapper module. Created and updated timestamp fields belong to Task 1.05 (shared base model conventions).
- Status: Completed (closed 2026-12-06). Timestamp scope confirmed by the owner. The shared utilities tests in `core/tests/test_shared_utilities.py` ran in the Phase 1 closure suite (220 passed, 1 skipped, coverage 100%).

## Task 1.03 — Database foundation

**Approved record (proposal removed after completion; owner decisions locked 2026-03-12):**

- PostgreSQL settings: pure function `database_settings(environ)` in `app_settings/settings/database.py`. `base.py` calls it with `os.environ`. Host, port, name, and user have Compose-matching defaults. `POSTGRES_PASSWORD` has no default and must be non-empty in every environment, including tests.
- Connection handling: `CONN_MAX_AGE = 60`, `CONN_HEALTH_CHECKS = True`.
- Transactions: `ATOMIC_REQUESTS = False` (explicit). Open `transaction.atomic()` in service code when needed. No shared helper in 1.03.
- Health: `core/database.check_database()` runs `SELECT 1`, returns a boolean, never raises, never logs or returns connection details. Exposed at anonymous `GET /health/db/` (`ok` / `unavailable` only). Network restriction of the probe is infra; rate limiting is a candidate for Task 1.08.
- Test database: pytest-django `test_<name>`; vendor must be PostgreSQL.
- Migrations: no models and no migrations in 1.03. `DEFAULT_AUTO_FIELD` remains `BigAutoField`. Host-side helper: `scripts/run-backend-tests.ps1` (loads `.env`, Compose port 5433).
- Verification: `.\scripts\run-backend-tests.ps1` — 76 collected, 76 passed, 0 failed, coverage 100%. Status: Completed (`docs/engineering/task-status.md`).

## Task 1.04 — Custom user model

**Approved record (proposal removed after completion; owner decisions from the proposal's section 10a, recorded here):**

- App `user`, model `User`, `AUTH_USER_MODEL = "user.User"`.
- Primary key: integer `BigAutoField` plus `public_id` UUID (`unique`, `default=uuid.uuid4`, not editable), used in URLs and API responses. Approved.
- Login identifier: email (`USERNAME_FIELD = "email"`). No username field.
- Email normalisation: strip and lowercase the whole address on every write path (manager and `save()`). Approved. This is stricter than Django's default, which lowercases only the domain.
- Email uniqueness: `email` is `unique=True` (required by Django check `auth.E003`), plus `UniqueConstraint(Lower("email"))`.
- Password: Django hashers via `set_password`. `create_user` runs `AUTH_PASSWORD_VALIDATORS` when a password is given. Without a password the account gets an unusable password. Reset and change belong to Task 2.05.
- Privilege flags: `create_user` always stores `is_staff=False` and `is_superuser=False`. `create_superuser` requires both to be `True`.
- Status: `is_active` (default `True`) and `is_staff` (default `False`) are model fields. `is_superuser` comes from `PermissionsMixin`.
- Timestamps: `created_at` (`auto_now_add`) and `updated_at` (`auto_now`) are declared on `User` now. The owner's reply did not say which option was chosen, so this is recorded as assumed. Confirm it (see `../phase-02-identity-and-authentication/PHASE-02.md`, start-up checklist).
- Admin: `ModelAdmin` with email search, password excluded from forms, add permission disabled. Users are created through `createsuperuser`, the manager, or later invite flows. Approved.
- Migration: `user/migrations/0001_initial.py` was hand-written and approved, subject to `makemigrations --check` passing.
- Settings: the `base.py` and `pyproject.toml` edits were approved as written.
- Dependencies: none added.
- Verification: `scripts/run-backend-tests.ps1 user/tests/test_user_model.py --create-db`: 41 passed. Full suite at that point: 117 passed, coverage 100%.
- Status: Completed (closed 2026-12-06).

## Task 1.05 — Shared base model conventions

**Approved record (proposal removed after completion; the full summary is in `PHASE-01.md`, Task 1.05):**

- `BaseModel` (abstract): `created_at`, `updated_at`. The integer primary key is kept.
- `SoftDeleteModel` (abstract, opt-in): `deleted_at`, `soft_delete()`, `restore()`, `objects` (default), `all_objects`. `.delete()` is a soft delete. `delete(hard=True)` is the real delete.
- Defect found by test: a child model that declares its own `Meta` lost the parent's default manager. The owner chose Option C: declare `objects` before `all_objects`. Applied.
- Audit fields are not on the base. Audit belongs to the `audit` app.
- Open: R1 (`deleted` boolean versus `deleted_at`) and R2 (nullable timestamps). The implementation follows the proposal, not these recommendations.
- Tests: `core/tests/test_base_model.py`, 28 passed.
- Status: Completed.

## Task 1.06 — Application module structure

**Approved record (proposal removed after completion; the approved map is in `PHASE-01.md`, Task 1.06):**

- O1: `user` stays the identity app. `accounts` is used only for sign-in provider links and sessions.
- O2: app folders are created in the phase that first needs them, not now.
- O3: `permissions` is kept as an app for permission classes and roles, with no models until Phase 3.
- O4: the recommendation was to merge 1.04 and 1.05 to `main` before later work. This has not been done. All Phase 1 work is on task branches and `phase-1-completed`. See `../phase-02-identity-and-authentication/PHASE-02.md`.
- Tests: `core/tests/test_app_structure.py`, 4 passed, 1 skipped. The skip is the audit-app check, which waits for the `audit` app in Phase 2.
- Status: Completed.

## Task 1.07 — Backend error handling

**Approved record (proposal removed after completion; the summary is in `PHASE-01.md`, Task 1.07):**

- Services raise `DomainError` and its subclasses. The shared handler maps them to HTTP status codes and returns `{"detail", "code"}`. Unknown exceptions return a generic 500.
- Tenant rule: a foreign-tenant object is reported as not found (404), never forbidden (403).
- Open for Phase 2: R1 (response envelope) and R2 (unauthenticated status under session authentication). Both are in `../phase-02-identity-and-authentication/PHASE-02.md`.
- Tests: `core/tests/test_domain_exceptions.py`, 29 passed.
- Status: Completed.

## Task 1.08 — Logging and observability foundation

**Approved record (proposal removed after completion; the summary is in `PHASE-01.md`, Task 1.08):**

- O1: `request_id` is the field name. O2: JSON logs by default. O3: `LOG_FORMAT` added to `.env.example`. O4: OpenTelemetry deferred to Phase 12.
- Standard library only. Redaction by key and by text. The access log has no query string and no headers. `/health/` is liveness, `/health/db/` is readiness.
- Tests: `core/tests/test_observability.py`, 42 passed. Full suite: 220 passed, 1 skipped, coverage 100%.
- Status: Completed (closed 2026-12-06).
