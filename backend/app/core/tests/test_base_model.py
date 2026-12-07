"""Task 1.05 — Shared base model conventions tests.

Written before the implementation (CLAUDE.md section 4, step 4). Until
`core.models` defines `BaseModel` and `SoftDeleteModel`, the import below fails
with ImportError. That is the expected red state.

Decisions these tests encode (proposal in
docs/engineering/proposals/task-1.05-proposal.md, awaiting project-owner
approval; the owner may change any of them, and the tests change with them):

- `core.models.BaseModel` is an abstract model with `created_at` (auto_now_add)
  and `updated_at` (auto_now). No primary-key override: every model keeps the
  Django default BigAutoField (DEFAULT_AUTO_FIELD). Public UUIDs stay a
  per-model choice, as the User model does with `public_id`.
- `core.models.SoftDeleteModel` is an abstract mixin for models that need soft
  deletion. It is NOT applied to BaseModel, so models that do not need it do not
  inherit it. It adds a nullable `deleted_at`, a `soft_delete()` method that
  sets it, a `restore()` method that clears it, and two managers: `objects`
  excludes soft-deleted rows, `all_objects` includes them.
- Soft deletion never removes the row. `delete()` on a soft-deleted instance
  is a hard delete only when called with `hard=True`; the default `delete()`
  is replaced by `soft_delete()` so a plain `.delete()` cannot erase audit
  history by accident.
- No audit fields are added to the base. Audit records live in the `audit`
  app (roadmap 1.06). The base only guarantees that timestamps are present and
  set by the database layer, which the audit pipeline can read.
- The `User` model in `user.models` keeps its own timestamps for now. A test
  below records that BaseModel is available to it; moving User onto BaseModel is
  a separate owner decision.

Unit cases need no database. Cases marked `django_db` need the Compose
PostgreSQL service on the port in .env. Those cases use the concrete sample
models defined at the top of this file. They have no migrations, so the test
database must be created with `--no-migrations` (or pytest-django's equivalent)
for their tables to exist. The proposal lists this as an open point.

Host-side run (from the repo root):  scripts/run-backend-tests.ps1 core/tests/test_base_model.py
Or from backend/app/:                python -m pytest core/tests/test_base_model.py
"""

import inspect
from datetime import timedelta

import pytest
from django.db import models
from django.utils import timezone

from core.models import BaseModel, SoftDeleteManager, SoftDeleteModel


class TimestampSample(BaseModel):
    """Concrete model used only by these tests. Lives in the test module, not a migration."""

    name = models.CharField(max_length=50)

    class Meta:
        app_label = "core"


class SoftDeleteSample(SoftDeleteModel):
    """Concrete soft-delete model used only by these tests."""

    name = models.CharField(max_length=50)

    class Meta:
        app_label = "core"


# --- Structure (unit) -------------------------------------------------------


@pytest.mark.unit
def test_base_model_is_abstract():
    assert BaseModel._meta.abstract is True


@pytest.mark.unit
def test_soft_delete_model_is_abstract():
    assert SoftDeleteModel._meta.abstract is True


@pytest.mark.unit
def test_base_model_declares_timestamps():
    assert BaseModel._meta.get_field("created_at").auto_now_add is True
    assert BaseModel._meta.get_field("updated_at").auto_now is True


@pytest.mark.unit
def test_base_model_does_not_override_primary_key():
    # No explicit primary key on the base: every model keeps the default.
    assert not any(field.primary_key for field in BaseModel._meta.local_fields)


@pytest.mark.unit
def test_base_model_has_no_soft_delete_or_audit_fields():
    names = {field.name for field in BaseModel._meta.get_fields()}
    assert "deleted_at" not in names
    assert "created_by" not in names
    assert "updated_by" not in names


@pytest.mark.unit
def test_soft_delete_model_declares_nullable_deleted_at():
    field = SoftDeleteModel._meta.get_field("deleted_at")
    assert isinstance(field, models.DateTimeField)
    assert field.null is True
    assert field.blank is True


@pytest.mark.unit
def test_soft_delete_model_does_not_inherit_from_base_model():
    # Soft deletion is opt-in. Models that need only timestamps must not get it.
    assert not issubclass(SoftDeleteModel, BaseModel)


@pytest.mark.unit
def test_soft_delete_model_provides_both_managers():
    managers = {manager.name for manager in SoftDeleteModel._meta.managers}
    assert {"objects", "all_objects"} <= managers


@pytest.mark.unit
def test_soft_delete_model_exposes_expected_methods():
    for name in ("soft_delete", "restore"):
        assert callable(getattr(SoftDeleteModel, name, None)), name


@pytest.mark.unit
def test_soft_delete_default_delete_is_overridden():
    # A plain .delete() must not be the Django hard delete for this model.
    assert SoftDeleteModel.delete is not models.Model.delete


@pytest.mark.unit
def test_soft_delete_hard_delete_requires_explicit_flag():
    signature = inspect.signature(SoftDeleteModel.delete)
    assert "hard" in signature.parameters
    assert signature.parameters["hard"].default is False


@pytest.mark.unit
def test_user_model_can_use_base_model():
    # Records that the shared base is usable by the User model. Moving User onto
    # BaseModel is an owner decision (see proposal section 6).
    from user.models import User

    assert issubclass(BaseModel, models.Model)
    assert "created_at" in {field.name for field in User._meta.get_fields()}


# --- Behaviour (django_db) --------------------------------------------------


@pytest.mark.django_db
def test_timestamps_are_set_on_create():
    row = TimestampSample.objects.create(name="first")
    assert row.created_at is not None
    assert row.updated_at is not None
    assert abs(row.created_at - timezone.now()) < timedelta(seconds=10)


@pytest.mark.django_db
def test_created_at_is_not_changed_on_update():
    row = TimestampSample.objects.create(name="first")
    original = row.created_at
    row.name = "second"
    row.save()
    row.refresh_from_db()
    assert row.created_at == original


@pytest.mark.django_db
def test_updated_at_moves_forward_on_update():
    row = TimestampSample.objects.create(name="first")
    before = row.updated_at
    row.name = "second"
    row.save()
    row.refresh_from_db()
    assert row.updated_at > before


@pytest.mark.django_db
def test_created_at_cannot_be_set_by_caller_on_create():
    forged = timezone.now() - timedelta(days=365)
    row = TimestampSample.objects.create(name="first", created_at=forged)
    row.refresh_from_db()
    assert row.created_at > forged + timedelta(days=300)


@pytest.mark.django_db
def test_primary_key_is_auto_integer_and_assigned_on_create():
    row = TimestampSample.objects.create(name="first")
    assert isinstance(row.pk, int)
    assert row.pk is not None


@pytest.mark.django_db
def test_soft_delete_sets_deleted_at_and_keeps_row():
    row = SoftDeleteSample.objects.create(name="kept")
    row.soft_delete()
    row.refresh_from_db()
    assert row.deleted_at is not None
    assert SoftDeleteSample.all_objects.filter(pk=row.pk).exists()


@pytest.mark.django_db
def test_soft_deleted_rows_are_hidden_from_default_manager():
    live = SoftDeleteSample.objects.create(name="live")
    gone = SoftDeleteSample.objects.create(name="gone")
    gone.soft_delete()
    assert list(SoftDeleteSample.objects.values_list("pk", flat=True)) == [live.pk]


@pytest.mark.django_db
def test_all_objects_manager_includes_soft_deleted_rows():
    live = SoftDeleteSample.objects.create(name="live")
    gone = SoftDeleteSample.objects.create(name="gone")
    gone.soft_delete()
    pks = set(SoftDeleteSample.all_objects.values_list("pk", flat=True))
    assert pks == {live.pk, gone.pk}


@pytest.mark.django_db
def test_restore_clears_deleted_at_and_reappears():
    row = SoftDeleteSample.objects.create(name="back")
    row.soft_delete()
    row.restore()
    row.refresh_from_db()
    assert row.deleted_at is None
    assert SoftDeleteSample.objects.filter(pk=row.pk).exists()


@pytest.mark.django_db
def test_plain_delete_is_soft_and_keeps_row():
    row = SoftDeleteSample.objects.create(name="plain")
    row.delete()
    assert SoftDeleteSample.all_objects.filter(pk=row.pk).exists()
    assert not SoftDeleteSample.objects.filter(pk=row.pk).exists()


@pytest.mark.django_db
def test_hard_delete_removes_row_only_when_explicitly_requested():
    row = SoftDeleteSample.objects.create(name="hard")
    row.delete(hard=True)
    assert not SoftDeleteSample.all_objects.filter(pk=row.pk).exists()


@pytest.mark.django_db
def test_soft_delete_is_idempotent_and_keeps_first_timestamp():
    row = SoftDeleteSample.objects.create(name="twice")
    row.soft_delete()
    row.refresh_from_db()
    first = row.deleted_at
    row.soft_delete()
    row.refresh_from_db()
    assert row.deleted_at == first


@pytest.mark.django_db
def test_soft_delete_does_not_touch_other_rows():
    keep = SoftDeleteSample.objects.create(name="keep")
    target = SoftDeleteSample.objects.create(name="target")
    target.soft_delete()
    keep.refresh_from_db()
    assert keep.deleted_at is None


@pytest.mark.unit
def test_default_manager_is_objects_not_all_objects():
    # `objects` is declared first in SoftDeleteModel, so it is the default manager
    # even for a child that declares its own Meta.
    assert type(SoftDeleteSample._default_manager) is SoftDeleteManager


@pytest.mark.django_db
def test_alive_queryset_returns_only_non_deleted_rows():
    live = SoftDeleteSample.objects.create(name="live")
    gone = SoftDeleteSample.objects.create(name="gone")
    gone.soft_delete()
    pks = set(SoftDeleteSample.objects.alive().values_list("pk", flat=True))
    assert pks == {live.pk}


@pytest.mark.django_db
def test_restore_on_live_row_is_a_noop():
    row = SoftDeleteSample.objects.create(name="live")
    row.restore()
    row.refresh_from_db()
    assert row.deleted_at is None
    assert SoftDeleteSample.objects.filter(pk=row.pk).exists()
