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
