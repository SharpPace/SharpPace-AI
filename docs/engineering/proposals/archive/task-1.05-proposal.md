# Task 1.05 — Shared base model conventions: proposal

**Status:** Awaiting project-owner approval — DO NOT IMPLEMENT DIRECTLY IN IDE.
**Branch:** `task/1.05-shared-base-model` (created from `task/1.04-custom-user-model`, because 1.04 is not yet merged to `main`; see section 9).
**Roadmap source:** `docs/engineering/Master-Development-Roadmap.md`, Task 1.05 (lines 862–871).
**Test file (written, red):** `backend/app/core/tests/test_base_model.py`.

---

## 1. Scope

Roadmap 1.05 asks for: primary-key convention, created timestamp, updated timestamp, soft-deletion policy where required, audit-compatible metadata, shared model behaviour. It also says: "Do not force every model to inherit unnecessary fields or behaviours."

This proposal defines two abstract bases in `core/models.py`:

| Base | Purpose | Who inherits |
|---|---|---|
| `BaseModel` | `created_at`, `updated_at` | Any model that needs timestamps |
| `SoftDeleteModel` | `deleted_at`, `soft_delete()`, `restore()`, soft-aware managers, guarded `delete()` | Only models that need soft deletion |

## 2. Decisions

| # | Topic | Proposed decision | Reason |
|---|---|---|---|
| D1 | Primary key | No override. Every model keeps Django `BigAutoField` (`DEFAULT_AUTO_FIELD` is already set in `base.py:100`). | Matches the 1.04 User model. Integer PK for joins, UUID only where exposed (`public_id`). |
| D2 | Created timestamp | `created_at = DateTimeField(auto_now_add=True)` | Set by the server on insert, not by callers. Test `test_created_at_cannot_be_set_by_caller_on_create`. |
| D3 | Updated timestamp | `updated_at = DateTimeField(auto_now=True)` | Set on every `save()`. |
| D4 | Soft deletion | Opt-in `SoftDeleteModel`. Not part of `BaseModel`. | Roadmap: do not force unnecessary behaviour. Only domain models that must keep history (for example agents, conversations, knowledge sources) inherit it. Final list is decided in each owning phase. |
| D5 | Soft-deleted row | `deleted_at` nullable. `soft_delete()` sets it once and is idempotent (the first timestamp is kept). `restore()` clears it. | Keeps audit history. |
| D6 | Managers | `objects` excludes soft-deleted rows (default). `all_objects` includes them. | Default queries cannot leak deleted data. Admin or audit code opts in explicitly. |
| D7 | `delete()` | Overridden. `delete()` soft-deletes. `delete(hard=True)` performs the real Django delete and must be requested explicitly. | A plain `.delete()` cannot erase audit history by accident. |
| D8 | Audit metadata | No `created_by` / `updated_by` in the base. The audit trail belongs to the `audit` app (roadmap 1.06). The base guarantees server-set timestamps, which the audit pipeline reads. | Avoids duplicating audit logic in every table. Keeps secrets and message content out of model rows (CLAUDE.md section 6). |
| D9 | User model | Left unchanged in this task. The test only checks that `User` still has `created_at`. Moving `User` onto `BaseModel` is a separate owner decision. | Changing User's base would need a migration check, and 1.04 is already verified. |

## 3. Files

### 3.1 New file: `backend/app/core/models.py`

Full content:

```python
"""Shared abstract model bases (Task 1.05).

Models inherit only the behaviour they need:

- BaseModel: created_at and updated_at, set by the database layer.
- SoftDeleteModel: opt-in soft deletion. Not part of BaseModel.

Primary keys are not overridden here. Every model keeps Django's default
BigAutoField. A public UUID is added per model where it is exposed (see
user.models.User.public_id).
"""

from django.db import models
from django.utils import timezone


class BaseModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class SoftDeleteQuerySet(models.QuerySet):
    def alive(self):
        return self.filter(deleted_at__isnull=True)


class SoftDeleteManager(models.Manager.from_queryset(SoftDeleteQuerySet)):
    """Default manager. Hides soft-deleted rows."""

    def get_queryset(self):
        return super().get_queryset().filter(deleted_at__isnull=True)


class SoftDeleteModel(models.Model):
    """Abstract base for models that keep soft-deleted rows.

    `objects` hides soft-deleted rows. `all_objects` includes them. A plain
    `.delete()` is a soft delete. `delete(hard=True)` is the real delete and
    must be requested explicitly.
    """

    deleted_at = models.DateTimeField(null=True, blank=True, db_index=True)

    objects = SoftDeleteManager()
    all_objects = models.Manager()

    class Meta:
        abstract = True

    def soft_delete(self):
        if self.deleted_at is None:
            self.deleted_at = timezone.now()
            self.save(update_fields=["deleted_at"])

    def restore(self):
        if self.deleted_at is not None:
            self.deleted_at = None
            self.save(update_fields=["deleted_at"])

    def delete(self, using=None, keep_parents=False, hard=False):
        if hard:
            return super().delete(using=using, keep_parents=keep_parents)
        self.soft_delete()
        return None
```

Notes on the file:
- `update_fields` on `soft_delete()` and `restore()` avoids overwriting other fields.
- `updated_at` is not in `update_fields`, so `BaseModel`'s auto timestamp does not apply to `SoftDeleteModel` alone. That is intentional for `SoftDeleteModel`, which is independent of `BaseModel` (D4). A model that needs both inherits both, and then `updated_at` should be included in `update_fields`. The implementation must handle that: see open point O2.
- `SoftDeleteQuerySet.alive()` is kept for explicit filtering. It is a small helper, not a second copy of the filter.

### 3.2 No other production file changes

No changes to `user/models.py`, settings, or migrations. The test file defines its own sample models with `app_label = "core"`, and they have no migrations (see open point O1).

## 4. Database impact

- No migration is proposed for the base classes themselves. Abstract models add no tables.
- The sample models in the test file exist only in the test run.
- Real soft-deletable models will add `deleted_at` in their own phase migrations, which will be reviewed separately.
- Rollback: none needed for this task, because no table changes.

## 5. Security impact

- `delete()` defaults to soft delete, so a routine delete cannot remove audit history. Hard delete needs an explicit `hard=True`, which code review should watch.
- The default manager hides soft-deleted rows, so tenant-scoped querysets built on it do not expose deleted records. Tenant isolation remains the job of the tenant-scoping helper (phase 3), not this task.
- Timestamps are server-set (`auto_now`, `auto_now_add`), so callers cannot forge them.
- No secrets, tokens, or message content are stored or logged.
- `all_objects` is a deliberate opt-in. Admin and audit code that uses it must enforce permissions itself.

## 6. Test mapping

| Test (`core/tests/test_base_model.py`) | Behaviour covered | Decision |
|---|---|---|
| `test_base_model_is_abstract` | BaseModel is abstract | D2, D3 |
| `test_soft_delete_model_is_abstract` | SoftDeleteModel is abstract | D4 |
| `test_base_model_declares_timestamps` | created_at and updated_at flags | D2, D3 |
| `test_base_model_does_not_override_primary_key` | No PK override | D1 |
| `test_base_model_has_no_soft_delete_or_audit_fields` | No deleted_at, created_by, updated_by on base | D8, D4 |
| `test_soft_delete_model_declares_nullable_deleted_at` | deleted_at nullable and blank | D5 |
| `test_soft_delete_model_does_not_inherit_from_base_model` | Soft delete is opt-in | D4 |
| `test_soft_delete_model_provides_both_managers` | objects and all_objects exist | D6 |
| `test_soft_delete_model_exposes_expected_methods` | soft_delete and restore exist | D5 |
| `test_soft_delete_default_delete_is_overridden` | delete() is overridden | D7 |
| `test_soft_delete_hard_delete_requires_explicit_flag` | hard defaults to False | D7 |
| `test_user_model_can_use_base_model` | User still has created_at; BaseModel usable | D9 |
| `test_timestamps_are_set_on_create` | Timestamps set on insert | D2, D3 |
| `test_created_at_is_not_changed_on_update` | created_at stable | D2 |
| `test_updated_at_moves_forward_on_update` | updated_at moves on save | D3 |
| `test_created_at_cannot_be_set_by_caller_on_create` | Caller cannot forge created_at | D2, section 5 |
| `test_primary_key_is_auto_integer_and_assigned_on_create` | Integer PK assigned | D1 |
| `test_soft_delete_sets_deleted_at_and_keeps_row` | Row kept, deleted_at set | D5 |
| `test_soft_deleted_rows_are_hidden_from_default_manager` | objects hides deleted rows | D6 |
| `test_all_objects_manager_includes_soft_deleted_rows` | all_objects includes deleted rows | D6 |
| `test_restore_clears_deleted_at_and_reappears` | restore | D5 |
| `test_plain_delete_is_soft_and_keeps_row` | Plain delete is soft | D7 |
| `test_hard_delete_removes_row_only_when_explicitly_requested` | hard=True is real delete | D7 |
| `test_soft_delete_is_idempotent_and_keeps_first_timestamp` | Repeat soft delete keeps first time | D5 |
| `test_soft_delete_does_not_touch_other_rows` | Isolation between rows | D5 |

Expected failures before implementation: the module fails at collection with `ModuleNotFoundError: No module named 'core.models'`. Confirmed on the host run (section 7).

## 7. Test results (red state)

Command: `scripts/run-backend-tests.ps1 core/tests/test_base_model.py`
Discovered: 0 collected. Errors: 1 (collection). Passed: 0. Failed: 0. Skipped: 0.
Reason: `ModuleNotFoundError: No module named 'core.models'`, at `core/tests/test_base_model.py:48`. This is the expected red state.

## 8. Sources consulted

| Source | What it says | Used? |
|---|---|---|
| `docs/engineering/Master-Development-Roadmap.md` lines 862–871 | Task 1.05 scope; "do not force unnecessary fields" | Adopted (D4, D8) |
| `backend/app/user/models.py` | Existing 1.04 User: integer PK, `public_id` UUID, `created_at`/`updated_at` | Kept (D1, D9) |
| `backend/app/app_settings/settings/base.py:100` | `DEFAULT_AUTO_FIELD = BigAutoField` | Kept (D1) |
| `backend/app/core/database.py`, `core/constants.py` | Existing shared helpers (no model base present) | Confirmed no duplicate exists; new file justified |
| `docs/engineering/task-status.md` | 1.05 status "Planned" | Will be updated (section 10) |
| `amos-remote` → `AmosDrf` index (`amos-drf-knowledge/llms.txt`) | Lists the model, testing, and RBAC files; says to fetch only the files that match the task. | Used to locate the model file |
| `amos-remote` → `AmosDrf` `amos-drf-model-patterns.md` | Domain models inherit an abstract `BaseModel` with `created_at`, `updated_at` (both nullable) and a `deleted` boolean. Public UUID beside the integer pk. Helper methods on models, business logic in services. | **Partly adopted.** UUID public ids and BaseModel timestamps are adopted (D1, D2, D3). The `deleted` boolean on every model is **not adopted**: it conflicts with the roadmap rule against forcing unnecessary fields (D4). Raised as recommendation R1. Timestamps stay non-null (see R2). |
| Context7 `/django/django`, version 5.2 (`Manager.from_queryset`, managers doc, 5.2.18 source) | `Manager.from_queryset(QuerySetClass)` returns a Manager subclass; subclassing the result is valid; abstract base models may set a custom default manager. | **Adopted.** `SoftDeleteManager(models.Manager.from_queryset(SoftDeleteQuerySet))` in section 3.1 matches the documented pattern. |
| Context7 `Model.delete` override | Not separately checked. The signature `delete(using=None, keep_parents=False)` is stable across Django 4.x and 5.x and is in the installed 5.2 line. | Adopted. The override is confirmed by the `hard=True` tests after implementation. |

Installed Django is 5.2.20. Context7 served the 5.2.18 source docs, the closest version it has.

**Recommendations (owner decision, not applied):**
- **R1 (soft delete flag):** Amos puts `deleted = BooleanField` on every domain model. This proposal uses `deleted_at` on an opt-in `SoftDeleteModel`. `deleted_at` keeps the time of deletion for audit, and opt-in matches the roadmap rule. Cost: a `deleted` boolean on every table would be simpler to query but adds a field everywhere.
- **R2 (nullable timestamps):** Amos sets `null=True` on `created_at` and `updated_at`. This proposal keeps them non-null, because `auto_now` always sets them. Cost: a migration would be needed for any table that already has nulls. No such table exists yet.

## 9. Open points for the project owner

- **O0 (process): resolved.** `amos-remote` and Context7 are now loaded in this project (`.mcp.json`). The source check in section 8 has been run. Decision needed: R1 and R2 in section 8.
- **O1 (test database):** The test sample models have no migrations. The test database must be built without migrations (`--no-migrations`, or the pytest-django equivalent) for them to exist. Option A (recommended): add `--no-migrations` only for `core/tests/test_base_model.py`. Option B: create the sample tables via a test-only migration in `core/tests/`. Option B needs a migration, which CLAUDE.md section 4 step 10 says must be proposed separately.
- **O2 (combined use):** A model that inherits both `BaseModel` and `SoftDeleteModel` must include `updated_at` in `update_fields` on soft delete, or `updated_at` stays stale. The implementation in 3.1 does not do this. Option A (recommended): leave as is, and document that combined models add `updated_at` to `update_fields`. Option B: a small override in `soft_delete()` that adds `updated_at` if the field exists.
- **O3 (User onto BaseModel):** D9 leaves `User` unchanged. Confirm whether `User` should inherit `BaseModel` in a later task.
- **O4 (branch):** `task/1.05-shared-base-model` branches from the unmerged 1.04 branch. CLAUDE.md says to branch from `main`. Merge 1.04 to `main` first, then I will rebase 1.05 onto it.

## 10. Status update

On approval and on incorporation, `docs/engineering/task-status.md` row 1.05 will move through the status values. It is currently "Planned". I have not changed it yet, because the task has not moved past test writing.

## 11. Next steps

1. Owner decides on O0–O4 and approves (or requests changes).
2. Owner incorporates `core/models.py` (section 3.1) manually in the IDE.
3. Rerun: `scripts/run-backend-tests.ps1 core/tests/test_base_model.py`, then the full suite, and report results exactly.
4. If a test fails because of implementation, a corrected full file is proposed and I wait.

## 12. Revision after test run: default manager defect

### 12.1 Test results (observed)

Command: `scripts/run-backend-tests.ps1 core/tests/test_base_model.py --cov-report=term-missing`
Discovered: 28. Passed: 27. Failed: 1. Skipped: 0.
Failing: `core/tests/test_base_model.py::test_default_manager_is_objects_not_all_objects`
Failure: `assert None == 'objects'` on `SoftDeleteSample._meta.default_manager_name`.

Coverage for `core/models.py` before the two added tests: 95% (missing line 27 `alive()`, and the branch at line 60 for `restore()` on a live row). The two tests added in section 12.2 target those lines. The coverage run after they were added has not been re-checked in this record; the last run showed total coverage of 52.27% across the whole backend, with `core/models.py` line coverage not re-reported.

### 12.2 Tests added in this revision

| Test | Covers | Result |
|---|---|---|
| `test_alive_queryset_returns_only_non_deleted_rows` | `SoftDeleteQuerySet.alive()` (line 27) | Passed |
| `test_restore_on_live_row_is_a_noop` | `restore()` branch where `deleted_at` is None (line 60) | Passed |
| `test_default_manager_is_objects_not_all_objects` | Default manager is `objects` | **Failed** (see 12.3) |

The import of `SoftDeleteManager` was added to the test file for the default-manager check.

### 12.3 Root cause

Django passes `Meta.default_manager_name` from an abstract base to a child only when the child does not declare its own `Meta`, or when the child's `Meta` extends the parent's `Meta`. `SoftDeleteSample` declares `class Meta: app_label = "core"`, so the setting is dropped. The default manager then falls back to the first manager declared, which is `all_objects`. In that state, ordinary queries return soft-deleted rows.

This affects any real model that declares its own `Meta` (for example, `ordering`). It is a defect in the current `core/models.py`, not only in the test.

### 12.4 Proposed correction (full file)

Recommended option (Option C from the discussion): declare `objects` first so it is the default by declaration order, and do not rely on `Meta` inheritance. The `all_objects` line is suppressed for DJ012 with a reason.

Full replacement content for `backend/app/core/models.py`:

```python
"""Shared abstract model bases (Task 1.05).

Models inherit only the behavior they need:

- BaseModel: created_at and updated_at, set by the database layer.
- SoftDeleteModel: opt-in soft deletion. Not part of BaseModel.

Primary keys are not overridden here. Every model keeps Django's default
BigAutoField. A public UUID is added per model where it is exposed (see
user.models.User.public_id).
"""

from django.db import models
from django.utils import timezone


class BaseModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class SoftDeleteQuerySet(models.QuerySet):
    def alive(self):
        return self.filter(deleted_at__isnull=True)


class SoftDeleteManager(models.Manager.from_queryset(SoftDeleteQuerySet)):
    """Default manager. Hides soft-deleted rows."""

    def get_queryset(self):
        return super().get_queryset().filter(deleted_at__isnull=True)


class SoftDeleteModel(models.Model):
    """Abstract base for models that keep soft-deleted rows.

    `objects` hides soft-deleted rows. `all_objects` includes them. A plain
    `.delete()` is a soft delete. `delete(hard=True)` is the real delete and
    must be requested explicitly.

    `objects` is declared first, so Django uses it as the default manager
    for every child model, including children that declare their own Meta.
    """

    deleted_at = models.DateTimeField(null=True, blank=True, db_index=True)

    objects = SoftDeleteManager()
    all_objects = models.Manager()  # noqa: DJ012 - must follow objects so objects stays the default manager

    class Meta:
        abstract = True

    def soft_delete(self):
        if self.deleted_at is None:
            self.deleted_at = timezone.now()
            self.save(update_fields=["deleted_at"])

    def restore(self):
        if self.deleted_at is not None:
            self.deleted_at = None
            self.save(update_fields=["deleted_at"])

    def delete(self, using=None, keep_parents=False, hard=False):
        if hard:
            return super().delete(using=using, keep_parents=keep_parents)
        self.soft_delete()
        return None
```

Changes against section 3.1:
- `all_objects` moves below `objects`, and `# noqa: DJ012` is added with the reason.
- `default_manager_name = "objects"` is removed from `Meta`. It is not needed when `objects` is declared first, and it was the setting Django dropped.
- Docstring explains the declaration order.

### 12.5 Verification after approval and incorporation

1. `scripts/run-backend-tests.ps1 core/tests/test_base_model.py --cov-report=term-missing` (expect 28 passed, `core/models.py` covered).
2. `python -m ruff check .` from `backend/app/` (expect DJ012 to be suppressed by the noqa; no other findings).
3. `python -m ruff format --check .`

If the default-manager test still fails after incorporation, I will propose a corrected full file and wait, per CLAUDE.md section 4 step 8.

### 12.5a Applied (owner-approved Option C)

- `core/models.py` was changed in the IDE to the Option C form (`objects` first, `all_objects` with `# noqa: DJ012`, no `default_manager_name`).
- The default-manager test was updated to drop the assertion on the removed `Meta` option. It now asserts only that the default manager is `SoftDeleteManager`.
- Result: `scripts/run-backend-tests.ps1 core/tests/test_base_model.py`: 28 passed, 0 failed.
- Ruff was not run: `ruff` is not installed in the host Python, and `uv run ruff` failed with "program not found". Lint still needs to be run.

### 12.6 Decision needed

- **Approve Option C** (declare `objects` first, `noqa` on `all_objects`, remove `default_manager_name`), or
- **Choose another option**: extend the parent `Meta` in every child model (documented Django pattern, but every model must remember it), or add a guard in `SoftDeleteModel` that fails at class creation when the default manager is not `objects`.

AWAITING PROJECT-OWNER APPROVAL — DO NOT IMPLEMENT DIRECTLY IN IDE.
