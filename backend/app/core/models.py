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
