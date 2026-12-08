"""Task 3.04 — PermissionDefinition model tests.

Written before the implementation (CLAUDE.md section 4, step 4). Until the
`permissions` app and `PermissionDefinition` exist, the imports below fail with
ImportError / ModuleNotFoundError. That is the expected red state.

Decisions these tests encode (proposal in Markdown, awaiting project-owner
approval; the owner may change any of them, and the tests change with them):

- P1: New app `permissions`; first model `PermissionDefinition`.
- P2: Platform-managed and global: no `organisation` FK.
- P3: Fields `public_id` (unique UUID), `permission_key` (CharField 100, unique),
  `resource` (CharField 50), `action` (CharField 50), `description` (CharField
  255, blank allowed), `risk_level` (low/medium/high, CHECK), `is_sensitive`,
  `is_delegable`, `is_active`. Inherits `core.models.BaseModel`.

Note: migration `0002_seed_permission_catalogue` seeds the 44 catalogue keys into
the test database, so these tests use keys that are not in the catalogue.
"""

import uuid

import pytest
from django.apps import apps
from django.db import IntegrityError, transaction

from core.models import BaseModel
from permissions.models import PermissionDefinition


def _make(key="zz.test_only", **overrides):
    values = {
        "permission_key": key,
        "resource": key.split(".", 1)[0],
        "action": key.split(".", 1)[1],
    }
    values.update(overrides)
    return PermissionDefinition.objects.create(**values)


@pytest.mark.unit
def test_app_label_is_permissions():
    assert apps.get_app_config("permissions").label == "permissions"


@pytest.mark.unit
def test_app_uses_bigautofield_default():
    config = apps.get_app_config("permissions")
    assert config.default_auto_field == "django.db.models.BigAutoField"


@pytest.mark.unit
def test_model_inherits_base_model():
    assert issubclass(PermissionDefinition, BaseModel)


@pytest.mark.unit
def test_primary_key_is_bigauto_integer():
    pk = PermissionDefinition._meta.pk
    assert pk.get_internal_type() == "BigAutoField"


@pytest.mark.unit
def test_public_id_is_unique_non_editable_uuid():
    field = PermissionDefinition._meta.get_field("public_id")
    assert field.unique is True
    assert field.editable is False
    assert field.default is uuid.uuid4


@pytest.mark.unit
def test_permission_key_is_bounded_and_unique():
    field = PermissionDefinition._meta.get_field("permission_key")
    assert field.max_length == 100
    assert field.unique is True


@pytest.mark.unit
def test_resource_and_action_are_bounded():
    assert PermissionDefinition._meta.get_field("resource").max_length == 50
    assert PermissionDefinition._meta.get_field("action").max_length == 50


@pytest.mark.unit
def test_description_is_bounded_and_may_be_blank():
    field = PermissionDefinition._meta.get_field("description")
    assert field.max_length == 255
    assert field.blank is True


@pytest.mark.unit
def test_meta_orders_by_permission_key():
    assert PermissionDefinition._meta.ordering == ["permission_key"]


@pytest.mark.unit
def test_resource_index_is_declared():
    names = {index.name for index in PermissionDefinition._meta.indexes}
    assert "permission_resource_idx" in names


@pytest.mark.unit
def test_risk_check_constraint_is_declared():
    names = {constraint.name for constraint in PermissionDefinition._meta.constraints}
    assert "permission_definition_risk_valid" in names


@pytest.mark.django_db
def test_defaults_are_low_risk_active_delegable_not_sensitive():
    permission = _make()
    assert permission.risk_level == "low"
    assert permission.is_sensitive is False
    assert permission.is_delegable is True
    assert permission.is_active is True


@pytest.mark.django_db
def test_public_id_is_generated_and_distinct():
    first = _make("zz.first")
    second = _make("zz.second")
    assert isinstance(first.public_id, uuid.UUID)
    assert first.public_id != second.public_id


@pytest.mark.django_db
def test_duplicate_permission_key_is_rejected_by_database():
    _make("zz.dupe")
    with pytest.raises(IntegrityError), transaction.atomic():
        _make("zz.dupe")


@pytest.mark.django_db
def test_invalid_risk_level_is_rejected_by_database_check():
    with pytest.raises(IntegrityError), transaction.atomic():
        _make("zz.badrisk", risk_level="critical")


@pytest.mark.django_db
def test_each_valid_risk_level_is_accepted():
    for index, level in enumerate(["low", "medium", "high"]):
        permission = _make(f"zz.risk{index}", risk_level=level)
        assert permission.risk_level == level


@pytest.mark.django_db
def test_str_returns_permission_key():
    assert str(_make("zz.render")) == "zz.render"
