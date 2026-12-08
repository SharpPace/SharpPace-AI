"""Task 3.09 — tenant-aware querysets and managers (Q1–Q3).

Written before the implementation (CLAUDE.md section 4, step 4). Until
`core/tenancy.py` exists, the import below fails with ModuleNotFoundError. That is
the expected red state.

Decisions these tests encode (proposal in Markdown, awaiting project-owner
approval; the owner may change any of them, and the tests change with them):

- Q1: `TenantOwnedModel` is an abstract `BaseModel` with a CASCADE `organisation`
  foreign key. Its related name is the pattern `%(app_label)s_%(class)s_set`. Its
  default manager is `TenantManager`, which is serialised into migrations.
- Q2: `TenantQuerySet.for_organisation(organisation)` filters to one tenant.
- Q3: `get_tenant_object_or_404(queryset, organisation, **filters)` returns the
  matching row from the given tenant only. A missing row, or a row that belongs to
  another tenant, raises `DomainNotFoundError` (404, not 403). A forged id from
  another tenant never leaks through.

No concrete model inherits `TenantOwnedModel` yet. The queryset and the helper are
therefore exercised on `TenantRole`, which is tenant-owned.
"""

import pytest
from core.tenancy import (
    TenantManager,
    TenantOwnedModel,
    TenantQuerySet,
    get_tenant_object_or_404,
)
from django.apps import apps

from core.exceptions import DomainNotFoundError
from core.models import BaseModel
from permissions.models import TenantRole


def _make_org(name, slug):
    organisation_model = apps.get_model("organisations", "Organisation")
    return organisation_model.objects.create(name=name, slug=slug)


def _role(org, role_key):
    return TenantRole.objects.create(organisation=org, name=role_key.title(), role_key=role_key)


# --- Q1: abstract base and manager ------------------------------------------


@pytest.mark.unit
def test_tenant_owned_model_is_abstract_base_model():
    assert TenantOwnedModel._meta.abstract is True
    assert issubclass(TenantOwnedModel, BaseModel)


@pytest.mark.unit
def test_organisation_foreign_key_cascades_with_app_scoped_related_name():
    field = TenantOwnedModel._meta.get_field("organisation")
    assert field.remote_field.on_delete.__name__ == "CASCADE"
    assert field.remote_field.related_name == "%(app_label)s_%(class)s_set"


@pytest.mark.unit
def test_tenant_manager_is_serialised_into_migrations():
    assert TenantManager.use_in_migrations is True


@pytest.mark.unit
def test_tenant_manager_builds_a_tenant_queryset():
    assert TenantManager._queryset_class is TenantQuerySet


# --- Q2: for_organisation ---------------------------------------------------


@pytest.mark.django_db
def test_for_organisation_returns_only_that_tenants_rows():
    acme = _make_org("Acme Retail", "acme-retail")
    globex = _make_org("Globex", "globex")
    acme_role = _role(acme, "support")
    _role(globex, "support")
    rows = TenantQuerySet(model=TenantRole).for_organisation(acme)
    assert list(rows) == [acme_role]


@pytest.mark.django_db
def test_for_organisation_with_no_rows_is_empty():
    acme = _make_org("Acme Retail", "acme-retail")
    globex = _make_org("Globex", "globex")
    _role(globex, "support")
    assert not TenantQuerySet(model=TenantRole).for_organisation(acme).exists()


@pytest.mark.django_db
def test_manager_queryset_supports_for_organisation_chaining():
    acme = _make_org("Acme Retail", "acme-retail")
    globex = _make_org("Globex", "globex")
    acme_role = _role(acme, "support")
    _role(globex, "support")
    manager = TenantManager()
    manager.model = TenantRole
    rows = manager.get_queryset().for_organisation(acme).filter(role_key="support")
    assert list(rows) == [acme_role]


# --- Q3: get_tenant_object_or_404 --------------------------------------------


@pytest.mark.django_db
def test_returns_the_same_tenant_row():
    acme = _make_org("Acme Retail", "acme-retail")
    role = _role(acme, "support")
    found = get_tenant_object_or_404(TenantRole.objects.all(), acme, pk=role.pk)
    assert found == role


@pytest.mark.django_db
def test_filters_are_applied_within_the_tenant():
    acme = _make_org("Acme Retail", "acme-retail")
    role = _role(acme, "support")
    found = get_tenant_object_or_404(TenantRole.objects.all(), acme, role_key="support")
    assert found == role


@pytest.mark.django_db
def test_foreign_tenant_row_raises_not_found():
    acme = _make_org("Acme Retail", "acme-retail")
    globex = _make_org("Globex", "globex")
    foreign = _role(globex, "support")
    with pytest.raises(DomainNotFoundError):
        get_tenant_object_or_404(TenantRole.objects.all(), acme, pk=foreign.pk)


@pytest.mark.django_db
def test_missing_id_raises_not_found():
    acme = _make_org("Acme Retail", "acme-retail")
    with pytest.raises(DomainNotFoundError):
        get_tenant_object_or_404(TenantRole.objects.all(), acme, pk=999_999)


@pytest.mark.django_db
def test_no_organisation_raises_not_found_and_never_matches_unscoped_rows():
    acme = _make_org("Acme Retail", "acme-retail")
    _role(acme, "support")
    with pytest.raises(DomainNotFoundError):
        get_tenant_object_or_404(TenantRole.objects.all(), None, role_key="support")


@pytest.mark.django_db
def test_forged_organisation_filter_cannot_reach_a_foreign_row():
    # Fails closed: the call raises rather than returning another tenant's row.
    acme = _make_org("Acme Retail", "acme-retail")
    globex = _make_org("Globex", "globex")
    foreign = _role(globex, "support")
    with pytest.raises((TypeError, DomainNotFoundError)):
        get_tenant_object_or_404(TenantRole.objects.all(), acme, pk=foreign.pk, organisation=globex)
