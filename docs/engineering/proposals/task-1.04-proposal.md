# Task 1.04 — Custom user model: implementation proposal

**Status:** Approved by the project owner (decisions recorded in section 10a). Implementation incorporated by the owner; verification run recorded in section 9a.
**Phase:** 1 (Django project foundation). **Source:** `PHASE-01.md` Task 1.04; `phase-01-spec.md` (Task 1.01 owner decision: app name `user`, `AUTH_USER_MODEL = user.User`).
**Tests:** `backend/app/user/tests/test_user_model.py` (41 cases, written first). Initial run is red, see section 9.

---

## 0. Review against Amos packs and Context7 (this revision)

| Source | What it says | Effect on this proposal |
|---|---|---|
| Amos DRF `amos-drf-model-patterns.md` | Domain models inherit an abstract `BaseModel` (timestamps). Public id is a UUID beside the integer pk. User model is `AbstractBaseUser` + `PermissionsMixin`, `USERNAME_FIELD='email'`, manager raises `ValueError` without email and normalises it. | D2 changed to integer pk + `public_id`. Email login, manager and `AbstractBaseUser` confirmed. Timestamps stay on `User` for now (D9). |
| Amos DRF `amos-drf-model-patterns.md` | `AUTH_USER_MODEL = 'core.User'` in Amos's sample. | Not adopted. Owner decision in `phase-01-spec.md` is app `user`. Kept. |
| Amos DRF `amos-drf-model-patterns.md` | `BaseModel` has a `deleted` soft-delete flag. | Not added. `amos-drf-recommendations.md` says an unread `deleted` field should not be added without a manager that hides deleted rows. Soft delete is a 1.05 question. |
| Amos DRF `amos-drf-recommendations.md` | Use `UniqueConstraint` and `CheckConstraint`, not `unique_together`. | Already the case: `UniqueConstraint(Lower("email"))`. |
| Amos DRF `amos-drf-recommendations.md` | Django 5.2 LTS is the suggested line. | Project pins Django 5.2.20. Confirmed. |
| Amos DRF `amos-drf-workflow-tdd.md` | Plan gate (GATE 1) before any model change; tests must fail for the right reason; stop on any error and wait. | Followed. This proposal is the GATE 1 plan. Owner approval is required before implementation. |
| Amos DRF `amos-drf-testing.md` | Django's test runner with `TestCase` and `APIClient`. Tests split into `tests/test_models.py`, `test_views.py`, etc. | Not adopted. The approved Phase 0 test-infrastructure spec (`phase-00-spec.md` Part D) and the Phase 1 record use pytest with pytest-django. Kept. The `tests/` package layout is adopted as a recommendation: the single `test_user_model.py` may later split into `test_models.py` and `test_manager.py`. Owner to choose. |
| Context7 `/pytest-dev/pytest-django` | `django_db` marker and `DJANGO_SETTINGS_MODULE` configuration. | Matches the test file's use of `django_db` and the `pyproject.toml` settings. No change needed. |
| Context7 `/django/django` (Django 5.2.20 docs) | Custom user: `AbstractBaseUser`, `BaseUserManager`, `create_user` raises `ValueError` without email, `set_password`, `create_superuser` sets flags, `get_by_natural_key` looks up by `USERNAME_FIELD`. | Matches the proposal. `get_by_natural_key` override normalises the lookup value, which the docs do not require. Kept. |
| Context7 (Django docs) | `BaseUserManager.normalize_email` lowercases only the domain. | Deviation: D4 lowercases the whole address. Flagged for owner approval (section 10). |
| Context7 (Django docs) | `aget_by_natural_key` async variant exists. | Inherited automatically. No code needed in this task. |

## 1. Decisions this proposal makes (owner to confirm or change)

| # | Area | Proposed decision | Why | Alternative if you disagree |
|---|---|---|---|---|
| D1 | App and model | App `user`, model `User`, `AUTH_USER_MODEL = "user.User"` | Already recorded in `phase-01-spec.md` | — |
| D2 | Primary key | Integer `BigAutoField` pk (the 1.03 default), plus `public_id = UUIDField(unique=True, default=uuid.uuid4, editable=False)` used in URLs and API responses. | Matches the Amos DRF model pattern (`amos-drf-model-patterns.md`: "public identifier beside the integer pk"). Keeps internal joins on integers and does not leak row counts through the pk. The forged-ID rule (CLAUDE.md section 6) is met by object-level checks, not by the pk format. | UUID as the pk itself (earlier draft; not Amos style) |
| D3 | Login identifier | Email (`USERNAME_FIELD = "email"`). No username field. | Pilot customers are e-commerce operators who sign in by email. | — |
| D4 | Email normalisation | Strip whitespace and lowercase the whole address on every save path (manager and `save()`). | Keeps login lookups consistent. Admin edits also pass through `save()`, so they cannot bypass it. | Lowercase domain only (Django default) |
| D5 | Email uniqueness | Two database layers: `email` is `unique=True` (required by Django check `auth.E003` for `USERNAME_FIELD`), and `UniqueConstraint(Lower("email"))` also blocks case variants written outside the manager. Emails are normalised to lowercase on every write path, so the two layers agree. | `auth.E003` requires `unique=True` on the field. The expression constraint alone does not satisfy it. | Only `unique=True` (case variants then rely on normalisation alone) |
| D6 | Password | Django hashers via `set_password`. `create_user` runs `AUTH_PASSWORD_VALIDATORS` when a password is given. Without a password, the account gets an unusable password (SSO or invite flows later). | Uses the existing Django validators. Password reset and change belong to Task 2.05. | Skip validation at creation |
| D7 | Privilege flags | `create_user` always stores `is_staff=False` and `is_superuser=False`. `create_superuser` rejects `is_staff=False` or `is_superuser=False`. | Prevents privilege escalation through caller-supplied kwargs. | Accept caller flags |
| D8 | Status | `is_active` (default `True`) and `is_staff` (default `False`) are model fields. `is_superuser` comes from `PermissionsMixin`. | Standard Django behaviour. Inactive users cannot authenticate (`ModelBackend`). | — |
| D9 | Timestamps | `created_at` (`auto_now_add`) and `updated_at` (`auto_now`) are declared directly on `User`. | The user model cannot wait for Task 1.05. Task 1.05 may move both fields into a shared abstract base, with no behaviour change and no migration. | Wait for 1.05 and sequence it first (owner call) |
| D10 | Admin | Registered with a `ModelAdmin`: email searchable, password excluded from forms, add permission disabled. Users are created through `createsuperuser`, the manager, or later invite flows, never through the admin form. | An admin add form would create accounts with no password path. Admin password management belongs to Task 2.05. | Full `UserAdmin` (needs `first_name`/`last_name`, not in scope) |
| D11 | Dependencies | None added. Uses Django 5.2.20 `AbstractBaseUser` and `PermissionsMixin`. | Dependencies are restricted to the approved stack. | — |

## 2. Files

| Action | Path | Purpose |
|---|---|---|
| Create | `backend/app/user/__init__.py` | Package marker (empty file) |
| Create | `backend/app/user/apps.py` | App configuration |
| Create | `backend/app/user/models.py` | `normalize_email`, `UserManager`, `User` |
| Create | `backend/app/user/admin.py` | Admin registration |
| Create | `backend/app/user/migrations/__init__.py` | Package marker (empty file) |
| Create | `backend/app/user/migrations/0001_initial.py` | Initial schema (section 6) |
| Edit | `backend/app/app_settings/settings/base.py` | Add `"user"` to `INSTALLED_APPS`; add `AUTH_USER_MODEL` (section 4) |
| Edit | `backend/app/pyproject.toml` | Add `"user"` to `testpaths` (section 4) |

`user/tests/__init__.py` and `user/tests/test_user_model.py` already exist (tests are the only backend files written directly).

Reuse check (CLAUDE.md 5a): no existing user, manager, or admin code exists in the repo. `core/` holds shared helpers only (`constants.py`, `database.py`, `exceptions.py`, `pagination.py`, `views.py`). The new app is the first feature app, so it is a new flat app under `backend/app/`, as the folder rule requires. `services.py` and `serializers.py`/`views.py` are not needed for this task, so they are not created.

## 3. Full file contents

### 3.1 `backend/app/user/__init__.py`

Empty file.

### 3.2 `backend/app/user/apps.py`

```python
from django.apps import AppConfig


class UserConfig(AppConfig):
    name = "user"
    verbose_name = "Users"
```

### 3.3 `backend/app/user/models.py`

```python
import uuid

from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.contrib.auth.models import PermissionsMixin
from django.contrib.auth.password_validation import validate_password
from django.db import models
from django.db.models import UniqueConstraint
from django.db.models.functions import Lower


def normalize_email(email):
    """Strip surrounding whitespace and lowercase the whole address.

    Applied on every write path (manager and model save), so no caller can
    store a value that the login lookup would fail to find.
    """
    if not email:
        return ""
    return email.strip().lower()


class UserManager(BaseUserManager):
    use_in_migrations = True

    @staticmethod
    def normalize_email(email):
        return normalize_email(email)

    def get_by_natural_key(self, username):
        return self.get(**{self.model.USERNAME_FIELD: self.normalize_email(username)})

    def _create(self, email, password, **extra_fields):
        normalized = self.normalize_email(email)
        if not normalized:
            raise ValueError("An email address is required.")
        user = self.model(email=normalized, **extra_fields)
        if password is None:
            user.set_unusable_password()
        else:
            validate_password(password, user=user)
            user.set_password(password)
        user.save(using=self._db)
        return user

    def create_user(self, email, password=None, **extra_fields):
        # Privilege flags are forced, never taken from the caller.
        extra_fields["is_staff"] = False
        extra_fields["is_superuser"] = False
        return self._create(email, password, **extra_fields)

    def create_superuser(self, email, password=None, **extra_fields):
        if extra_fields.get("is_staff") is False:
            raise ValueError("Superuser must have is_staff=True.")
        if extra_fields.get("is_superuser") is False:
            raise ValueError("Superuser must have is_superuser=True.")
        extra_fields["is_staff"] = True
        extra_fields["is_superuser"] = True
        return self._create(email, password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin):
    public_id = models.UUIDField(unique=True, default=uuid.uuid4, editable=False)
    email = models.EmailField(max_length=254, unique=True)
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = UserManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []

    class Meta:
        constraints = [
            UniqueConstraint(Lower("email"), name="user_email_ci_unique"),
        ]

    def save(self, *args, **kwargs):
        self.email = normalize_email(self.email)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.email
```

### 3.4 `backend/app/user/admin.py`

```python
from django.contrib import admin

from user.models import User


@admin.register(User)
class UserAdmin(admin.ModelAdmin):
    list_display = ("email", "is_active", "is_staff", "is_superuser", "created_at")
    list_filter = ("is_active", "is_staff", "is_superuser")
    search_fields = ("email",)
    ordering = ("email",)
    exclude = ("password",)
    readonly_fields = ("public_id", "last_login", "created_at", "updated_at")

    def has_add_permission(self, request):
        # Accounts are created through createsuperuser, the manager, or invite
        # flows (Task 2.05 and later), never through the admin add form.
        return False
```

### 3.5 `backend/app/user/migrations/__init__.py`

Empty file.

### 3.6 `backend/app/user/migrations/0001_initial.py`

Hand-written for review. Before approval, run `python manage.py makemigrations --check --dry-run` from `backend/app/`. The expected output is "No changes detected". Any other output means the migration and the model disagree, and the migration must be corrected before it is applied.

```python
import uuid

import django.db.models.functions.text
from django.db import migrations, models

import user.models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ("auth", "0012_alter_user_first_name_max_length"),
    ]

    operations = [
        migrations.CreateModel(
            name="User",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                (
                    "public_id",
                    models.UUIDField(default=uuid.uuid4, editable=False, unique=True),
                ),
                ("password", models.CharField(max_length=128, verbose_name="password")),
                (
                    "last_login",
                    models.DateTimeField(blank=True, null=True, verbose_name="last login"),
                ),
                (
                    "is_superuser",
                    models.BooleanField(
                        default=False,
                        help_text=(
                            "Designates that this user has all permissions without "
                            "explicitly assigning them."
                        ),
                        verbose_name="superuser status",
                    ),
                ),
                ("email", models.EmailField(max_length=254, unique=True)),
                ("is_active", models.BooleanField(default=True)),
                ("is_staff", models.BooleanField(default=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "groups",
                    models.ManyToManyField(
                        blank=True,
                        help_text=(
                            "The groups this user belongs to. A user will get all "
                            "permissions granted to each of their groups."
                        ),
                        related_name="user_set",
                        related_query_name="user",
                        to="auth.group",
                        verbose_name="groups",
                    ),
                ),
                (
                    "user_permissions",
                    models.ManyToManyField(
                        blank=True,
                        help_text="Specific permissions for this user.",
                        related_name="user_set",
                        related_query_name="user",
                        to="auth.permission",
                        verbose_name="user permissions",
                    ),
                ),
            ],
            options={
                "constraints": [
                    models.UniqueConstraint(
                        django.db.models.functions.text.Lower("email"),
                        name="user_email_ci_unique",
                    ),
                ],
            },
            managers=[
                ("objects", user.models.UserManager()),
            ],
        ),
    ]
```

Import note: every import in this file is used. `import user.models` is needed for the manager reference, and `django.db.models.functions.text` is needed for `Lower`. Ruff (`F401`) runs over migrations as well, so an unused import would fail `ruff check`.

### 3.7 `backend/app/app_settings/settings/base.py` (edit)

Edit 1. In `INSTALLED_APPS`, replace:

```python
    "drf_spectacular",
    "core",
]
```

with:

```python
    "drf_spectacular",
    "core",
    "user",
]
```

Edit 2. Directly after the `DATABASES = {...}` block, add:

```python
AUTH_USER_MODEL = "user.User"
```

No other change to `base.py`.

### 3.8 `backend/app/pyproject.toml` (edit)

Replace the line:

```toml
testpaths = ["core"]  # add each feature app here when its phase starts
```

with:

```toml
testpaths = ["core", "user"]  # add each feature app here when its phase starts
```

## 4. Settings and configuration impact

- `AUTH_USER_MODEL` must be set before the first migration that depends on it runs. The current database has no user tables from this project yet (1.03 has no models), so this is safe **provided the local Compose Postgres volume has not been used for migrations that touched `auth` or `admin`**. Check first: if it has, drop the dev database volume (`docker compose down -v` on the dev volume only, after owner confirmation). Do not run this against any shared or production database.
- Because Django's own `auth` and `admin` migrations depend on the swappable user model, a database that applied them before the swap cannot be migrated in place. There is no such database yet.

## 5. Database impact

| Object | Change |
|---|---|
| Table `user_user` | Created. Columns: `id bigint PK`, `public_id uuid UNIQUE`, `password varchar(128)`, `last_login timestamptz NULL`, `is_superuser bool`, `email varchar(254)`, `is_active bool`, `is_staff bool`, `created_at timestamptz`, `updated_at timestamptz`. |
| Indexes | Unique index on `email` (from `unique=True`). Unique functional index `user_email_ci_unique` on `lower(email)`. |
| M2M tables | `user_user_groups` and `user_user_user_permissions`, created by `PermissionsMixin`. |
| Data | None. No seed data and no data migration. |

**Rollback:** `python manage.py migrate user zero` drops the `user_user` table and its M2M tables. It does not restore `auth.User`. Because `AUTH_USER_MODEL` changes the swap target, rolling back the migration alone leaves the settings pointing at a missing model. The rollback is therefore: revert the `base.py` edit, then `migrate user zero`, then remove `user` from `INSTALLED_APPS`. On a fresh development database this is equivalent to dropping the database.

## 6. Security impact

| Control | How this proposal handles it |
|---|---|
| Privilege escalation | `create_user` forces `is_staff` and `is_superuser` to False. Only `create_superuser` sets them True. The admin cannot add users at all (D10). |
| Password storage | Django hashers only. Raw password is never stored, logged, or returned. `password` is excluded from the admin form. |
| Weak passwords at creation | `validate_password` runs on `create_user` and `create_superuser` when a password is given. |
| Account enumeration by ID | Integer pk stays internal. Clients use `public_id` (D2). Object-level ownership checks still apply in every endpoint (Task 3.11). |
| Case-variant duplicate accounts | Database constraint (D5), so raw ORM writes are also covered. |
| Login with inactive account | `ModelBackend` rejects inactive users. Tested. |
| Email as login identifier | Normalised on every write, so the login lookup cannot be bypassed by case or whitespace. |
| Secrets | None in code, settings, or migrations. No `.env` change. |
| Audit | No audit record is written by this task. Audit events belong to Task 4.14. |

Not covered by this task (owned by later tasks): password reset and change (2.05), email verification (2.06), account lockout and rate limiting (2.03 and 1.08), tenant membership (3.x), and backend token strategy (2.01, an open decision in CLAUDE.md section 3).

## 7. Test-mapping table

Each required test from `PHASE-01.md` Task 1.04 is mapped to the cases in `user/tests/test_user_model.py`.

| Required test (PHASE-01.md) | Test cases | Marker |
|---|---|---|
| User creation | `test_create_user_persists_normalised_email_and_hashed_password`, `test_create_user_defaults_to_active_non_staff_non_superuser`, `test_create_user_sets_primary_key_and_timestamps` | `django_db` |
| Required-field validation | `test_create_user_without_email_is_rejected` (2 cases: `""`, `None`), `test_blank_email_fails_model_validation` | `unit` |
| Unique identifier | `test_primary_key_is_integer_and_public_id_is_unique_uuid`, `test_public_id_is_stable_across_fetches`, `test_create_user_sets_primary_key_public_id_and_timestamps` | `unit`, `django_db` |
| Email handling | `test_normalize_email_strips_and_lowercases` (2 cases), `test_invalid_email_fails_model_validation` (4 cases), `test_email_uniqueness_is_case_insensitive_database_constraint`, `test_email_field_is_unique_for_django_username_check`, `test_user_model_passes_django_system_checks`, `test_duplicate_email_is_rejected_regardless_of_case`, `test_database_rejects_case_variant_duplicate_written_without_manager`, `test_get_username_returns_email` | `unit`, `django_db` |
| Password hashing | `test_set_password_stores_hash_not_raw_value`, `test_check_password_rejects_wrong_value`, `test_create_user_persists_normalised_email_and_hashed_password` | `unit`, `django_db` |
| Invalid password behaviour | `test_create_user_rejects_password_failing_validators`, `test_create_user_without_password_has_unusable_password` | `django_db` |
| Active and inactive status | `test_create_user_defaults_to_active_non_staff_non_superuser`, `test_inactive_user_cannot_authenticate`, `test_updated_at_changes_on_save_but_created_at_does_not` | `django_db`, `security` |
| Superuser creation | `test_create_superuser_grants_staff_superuser_and_active`, `test_create_superuser_rejects_demoted_flags` (2 cases) | `django_db`, `security` |
| Manager behaviour | `test_manager_is_user_manager`, `test_get_by_natural_key_normalises_the_lookup_value`, `test_get_by_natural_key_raises_for_unknown_email`, `test_active_user_authenticates_with_email_case_insensitively` | `unit`, `django_db` |
| Database constraints | `test_email_uniqueness_is_case_insensitive_database_constraint`, `test_duplicate_email_is_rejected_regardless_of_case`, `test_database_rejects_case_variant_duplicate_written_without_manager` | `unit`, `django_db` |
| Compatibility with Django auth | `test_auth_user_model_points_at_custom_user`, `test_get_user_model_returns_custom_user`, `test_login_identifier_is_email_without_username_field`, `test_wrong_password_does_not_authenticate` | `unit`, `django_db`, `security` |
| Creation and update timestamps | `test_timestamps_are_declared_on_the_model`, `test_updated_at_changes_on_save_but_created_at_does_not` | `unit`, `django_db` |
| Admin integration | `test_user_is_registered_in_admin_with_email_search_and_listing` | `unit` |
| Privilege flags (security) | `test_create_user_ignores_privilege_flags_passed_by_caller` (2 cases) | `django_db`, `security` |

Count: 41 test cases (35 functions; 6 parametrised functions expand to the extra cases).

## 8. Test plan adjustments

- `pyproject.toml` `testpaths` gains `"user"` (section 3.8), so the full suite collects the new app.
- The tests import `user.models`. Their first run fails at collection, which is the expected red state.
- After the owner incorporates the implementation, the expected result is 41 collected and 41 passed, with the full suite (76 existing plus 41) passing and coverage still at or above the fail-under threshold.

## 9. Initial test execution (before implementation)

Command: `scripts/run-backend-tests.ps1 user/tests/test_user_model.py`

```
collected 0 items / 1 error
ERROR user/tests/test_user_model.py
ModuleNotFoundError: No module named 'user.models'
```

Result: red, as expected. The only error is the missing module. No test ran. Failures will be re-reported after incorporation.

## 10. Open items for the owner

1. Confirm D2 (integer pk plus UUID `public_id`, as in Amos). This changes the earlier draft.
2. Confirm D4. Django's `BaseUserManager.normalize_email` (Context7, Django 5.2 docs) only lowercases the domain. This proposal lowercases the whole address, which is stricter and keeps login lookups and uniqueness consistent. It departs from the Django default, so it needs your explicit approval.
3. Confirm D9 (timestamps on `User` now, extracted in 1.05) or sequence 1.05 first.
4. Confirm D10 (admin cannot add users).
5. Approve the `base.py` and `pyproject.toml` edits. These are edits to existing files, so the change is shown as exact replacement text, not as the full file.
6. Migration `0001_initial.py` is hand-written. Approve it, or ask for it to be regenerated with `makemigrations` in a scratch copy and pasted in full before incorporation.

**Separate item:** Task 1.02 is still "Approved for manual incorporation" in `task-status.md`, with verification pending. It is not part of this proposal.

## 9a. Verification after owner incorporation

Command: `scripts/run-backend-tests.ps1 user/tests/test_user_model.py --create-db`

Result: 41 collected, 41 passed, 0 failed, 0 skipped. The earlier failures had two causes, both fixed in the test file:
- Two email-validation tests were marked `unit` but called `full_clean()`, which runs a uniqueness query. They now pass `validate_unique=False`.
- The test database was built before `AUTH_USER_MODEL` pointed at `user.User`. `--create-db` fixed the migration-history error.

Full suite: `scripts/run-backend-tests.ps1 --create-db` gives 117 passed (76 existing plus 41), coverage 100%.

Earlier red-phase issue: `makemigrations --check` reported `auth.E003` because `email` was not `unique=True`. Fixed in this proposal (section 3.3 and 3.6) and covered by the `call_command("check")` test.

## 10a. Owner decisions (approved)

| Item | Decision | Recorded as |
|---|---|---|
| 1 (D2) | Integer `BigAutoField` pk plus `public_id` UUID | Approved |
| 2 (D4) | Lowercase the whole email on every write path (stricter than Django's domain-only `normalize_email`) | Approved |
| 3 (D9) | Timestamps on `User` now | Assumed: the reply did not say which option. Confirm. If you want 1.05 first, `created_at` and `updated_at` move into the shared base later with no behaviour change |
| 4 (D10) | Admin cannot create users | Approved |
| 5 | `base.py` and `pyproject.toml` edits | Approved as written in section 3.7 and 3.8 |
| 6 | Hand-written `0001_initial.py` | Approved as written, subject to `makemigrations --check` passing. Owner to confirm |

Decisions D1, D3, D5 to D8, D11: unchanged from the proposal.

Status: verification passed. Task 1.04 is Verification passed in `task-status.md`. Completed status is for the owner to confirm.
