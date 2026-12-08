"""Reusable tenant scoping (Task 3.09)."""

from django.db import models

from core.exceptions import DomainNotFoundError
from core.models import BaseModel


class TenantQuerySet(models.QuerySet):
    def for_organisation(self, organisation):
        return self.filter(organisation=organisation)


class TenantManager(models.Manager.from_queryset(TenantQuerySet)):
    use_in_migrations = True


class TenantOwnedModel(BaseModel):
    organisation = models.ForeignKey(
        "organisations.Organisation",
        on_delete=models.CASCADE,
        related_name="%(app_label)s_%(class)s_set",
    )

    objects = TenantManager()

    class Meta:
        abstract = True


def get_tenant_object_or_404(queryset, organisation, **filters):
    """Return one organisation-scoped row or raise DomainNotFoundError (404-not-403)."""
    obj = queryset.filter(organisation=organisation, **filters).first()
    if obj is None:
        raise DomainNotFoundError("Not found.")
    return obj
