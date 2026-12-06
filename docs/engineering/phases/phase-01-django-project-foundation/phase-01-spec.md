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
