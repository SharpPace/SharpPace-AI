"""Task 3.05 — TenantRole model tests.

Written before the implementation (CLAUDE.md section 4, step 4). Until
`TenantRole` exists in `permissions.models`, the import below fails with
ImportError. That is the expected red state.

Decisions these tests encode (proposal in Markdown, awaiting project-owner
approval; the owner may change any of them, and the tests change with them):

- R1: `TenantRole` is tenant-owned. Fields: `public_id`, `organisation` FK
  CASCADE (related_name "roles"), `name` (100), `role_key` (SlugField 64),
  `description` (255, blank), `status` active/archived with a CHECK, `is_system`
  (default False), `version` (default 1). Inherits `BaseModel`.
- R2: `role_key` is unique per organisation, case-insensitively:
  `UniqueConstraint(Lower("role_key"), "organisation")`.
"""

import uuid

import pytest
from django.apps import apps
from django.db import IntegrityError, transaction
from django.db.models.deletion import CASCADE

from core.models import BaseModel
from permissions.models import TenantRole


def _role(org, role_key="support", **overrides):
    values = {"organisation": org, "name": role_key.title(), "role_key": role_key}
    values.update(overrides)
    return TenantRole.objects.create(**values)


@pytest.mark.unit
def test_model_inherits_base_model():
    assert issubclass(TenantRole, BaseModel)


@pytest.mark.unit
def test_organisation_is_cascading_fk_with_roles_related_name():
    field = TenantRole._meta.get_field("organisation")
    assert field.remote_field.on_delete is CASCADE
    assert field.remote_field.related_name == "roles"
    assert field.related_model._meta.label == "organisations.Organisation"


@pytest.mark.unit
def test_public_id_is_unique_non_editable_uuid():
    field = TenantRole._meta.get_field("public_id")
    assert field.unique is True
    assert field.editable is False
    assert field.default is uuid.uuid4


@pytest.mark.unit
def test_field_lengths_match_decision_r1():
    assert TenantRole._meta.get_field("name").max_length == 100
    assert TenantRole._meta.get_field("role_key").max_length == 64
    assert TenantRole._meta.get_field("role_key").get_internal_type() == "SlugField"
    description = TenantRole._meta.get_field("description")
    assert description.max_length == 255
    assert description.blank is True


@pytest.mark.unit
def test_meta_orders_by_role_key():
    assert TenantRole._meta.ordering == ["role_key"]


@pytest.mark.unit
def test_declared_constraints_and_index_names():
    constraint_names = {constraint.name for constraint in TenantRole._meta.constraints}
    assert {"tenant_role_org_key_unique", "tenant_role_status_valid"} <= constraint_names
    index_names = {index.name for index in TenantRole._meta.indexes}
    assert "tenant_role_org_status_idx" in index_names


@pytest.mark.django_db
def test_defaults_are_active_non_system_version_one(make_org):
    role = _role(make_org())
    assert role.status == TenantRole.Status.ACTIVE
    assert role.is_system is False
    assert role.version == 1
    assert role.description == ""


@pytest.mark.django_db
def test_status_choices_are_active_and_archived():
    assert set(TenantRole.Status.values) == {"active", "archived"}


@pytest.mark.django_db
def test_status_check_rejects_unknown_value(make_org):
    with pytest.raises(IntegrityError), transaction.atomic():
        _role(make_org(), role_key="retired", status="deleted")


@pytest.mark.django_db
def test_role_key_is_unique_within_an_organisation(make_org):
    org = make_org()
    _role(org, role_key="support")
    with pytest.raises(IntegrityError), transaction.atomic():
        _role(org, role_key="support")


@pytest.mark.django_db
def test_role_key_uniqueness_is_case_insensitive(make_org):
    org = make_org()
    _role(org, role_key="support")
    with pytest.raises(IntegrityError), transaction.atomic():
        _role(org, role_key="Support")


@pytest.mark.django_db
def test_same_role_key_is_allowed_in_another_organisation(make_org):
    first = _role(make_org("Acme Retail", "acme-retail"), role_key="support")
    second = _role(make_org("Globex", "globex"), role_key="support")
    assert first.pk != second.pk


@pytest.mark.django_db
def test_deleting_organisation_cascades_to_its_roles(make_org):
    org = make_org()
    _role(org, role_key="support")
    organisation_model = apps.get_model("organisations", "Organisation")
    organisation_model.objects.filter(pk=org.pk).delete()
    assert TenantRole.objects.filter(role_key="support").count() == 0


@pytest.mark.django_db
def test_str_includes_name_and_organisation_id(make_org):
    org = make_org()
    role = _role(org, role_key="support", name="Support Agent")
    assert str(role) == f"Support Agent ({org.pk})"
