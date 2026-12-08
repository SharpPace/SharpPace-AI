"""Task 3.01 — Organisation model tests.

Written before the implementation (CLAUDE.md section 4, step 4). Until the
`organisations` app and its `Organisation` model exist and the app is added to
INSTALLED_APPS, the import below fails with ModuleNotFoundError. That is the
expected red state.

Decisions these tests encode (proposal in Markdown, awaiting project-owner
approval; the owner may change any of them, and the tests change with them):

- D1: App `organisations`, model `Organisation`. The Organisation IS the tenant
  root. The logical ERD calls this entity `Tenant`; the approved Phase 1 app map
  (PHASE-01.md, Task 1.06) named the app `organisations`, and roadmap Task 3.01
  calls it the "Organisation model". Downstream tenant-owned models reference it
  and the FK column is `organisation`.
- D2: Integer primary key (BigAutoField) plus a unique, non-editable UUID
  `public_id`, mirroring `user.models.User`. The integer pk is never exposed.
- D3: `name` is required free text (max_length 255) and NOT globally unique:
  two unrelated SMEs may legitimately share a display name.
- D4: `slug` is the unique, URL-safe handle. Uniqueness is case-insensitive,
  enforced by a database UniqueConstraint on Lower("slug"), matching the
  `user_email_ci_unique` pattern.
- D5: `status` is a TextChoices field: active, suspended, closed. Default active.
  A database CheckConstraint rejects any other value. Closure is a status
  transition, not a row deletion (ERD section 16).
- D6: timestamps come from inheriting `core.models.BaseModel` (created_at
  auto_now_add, updated_at auto_now). The model does NOT inherit SoftDeleteModel.
- D7: `created_by` is a nullable FK to AUTH_USER_MODEL (on_delete SET_NULL),
  recording who created the organisation for provenance only. It is NOT the
  authority for ownership. Protected ownership (OrganisationOwnership) depends on
  membership and is deferred to Tasks 3.02 and 3.12 (ERD section 16 forbids an
  editable owner FK as the source of ownership). There is therefore no `owner`
  field on the model at this task.
- D8: No subscription/plan relationship in the MVP. Billing is modelled
  separately if and when it is scoped (rbac-design.md section 20).

Unit cases need no database. Cases marked `django_db` need the Compose
PostgreSQL service on the port in .env.

Host-side run (from the repo root):  scripts/run-backend-tests.ps1 organisations/tests/test_organisation_model.py
Or from backend/app/:                python -m pytest organisations/tests/test_organisation_model.py
"""

import uuid

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import CheckConstraint, UniqueConstraint
from django.db.models.functions import Lower

from core.models import BaseModel
from organisations.models import Organisation

PASSWORD = "Correct-Horse-9-battery"  # noqa: S105 - test fixture


def _make_user(email="founder@example.com"):
    return get_user_model().objects.create_user(email=email, password=PASSWORD)


# --- Model configuration (unit, no database) -------------------------------


@pytest.mark.unit
def test_model_lives_in_organisations_app():
    assert Organisation._meta.app_label == "organisations"


@pytest.mark.unit
def test_primary_key_is_integer_and_public_id_is_unique_uuid():
    assert Organisation._meta.pk.get_internal_type() == "BigAutoField"
    public_id = Organisation._meta.get_field("public_id")
    assert public_id.unique is True
    assert public_id.editable is False
    assert public_id.default is uuid.uuid4


@pytest.mark.unit
def test_inherits_shared_base_model_for_timestamps():
    assert issubclass(Organisation, BaseModel)
    assert Organisation._meta.get_field("created_at").auto_now_add is True
    assert Organisation._meta.get_field("updated_at").auto_now is True


@pytest.mark.unit
def test_name_is_required_free_text():
    name = Organisation._meta.get_field("name")
    assert name.get_internal_type() == "CharField"
    assert name.max_length == 255
    assert name.blank is False
    assert name.unique is False  # two SMEs may share a display name (D3)


@pytest.mark.unit
def test_slug_is_the_unique_handle():
    slug = Organisation._meta.get_field("slug")
    assert slug.get_internal_type() == "SlugField"


@pytest.mark.unit
def test_status_choices_and_default():
    status = Organisation._meta.get_field("status")
    values = {value for value, _label in status.choices}
    assert values == {"active", "suspended", "closed"}
    assert status.default == "active"


@pytest.mark.unit
def test_created_by_is_nullable_provenance_fk_not_ownership():
    created_by = Organisation._meta.get_field("created_by")
    assert created_by.null is True
    assert created_by.remote_field.on_delete.__name__ == "SET_NULL"
    # Ownership is a separate protected relationship (D7); no owner FK yet.
    field_names = {f.name for f in Organisation._meta.get_fields()}
    assert "owner" not in field_names


@pytest.mark.unit
def test_case_insensitive_slug_unique_constraint_declared():
    expected = UniqueConstraint(Lower("slug"), name="organisation_slug_ci_unique")
    assert any(
        isinstance(c, UniqueConstraint) and c.name == expected.name
        for c in Organisation._meta.constraints
    )


@pytest.mark.unit
def test_status_check_constraint_declared():
    assert any(
        isinstance(c, CheckConstraint) and c.name == "organisation_status_valid"
        for c in Organisation._meta.constraints
    )


# --- Behaviour (database) --------------------------------------------------


@pytest.mark.django_db
def test_create_sets_defaults():
    org = Organisation.objects.create(name="Acme Retail", slug="acme-retail")
    assert org.status == "active"
    assert isinstance(org.public_id, uuid.UUID)
    assert org.created_at is not None
    assert org.updated_at is not None
    assert org.created_by is None


@pytest.mark.django_db
def test_str_is_the_name():
    org = Organisation.objects.create(name="Acme Retail", slug="acme-retail")
    assert str(org) == "Acme Retail"


@pytest.mark.django_db
def test_slug_uniqueness_is_case_insensitive():
    Organisation.objects.create(name="Acme", slug="acme")
    with pytest.raises(IntegrityError), transaction.atomic():
        Organisation.objects.create(name="Acme Two", slug="ACME")


@pytest.mark.django_db
def test_same_name_allowed_for_different_organisations():
    Organisation.objects.create(name="Bloom Flowers", slug="bloom-london")
    # No exception: name is not globally unique (D3); only the slug is.
    Organisation.objects.create(name="Bloom Flowers", slug="bloom-leeds")
    assert Organisation.objects.filter(name="Bloom Flowers").count() == 2


@pytest.mark.django_db
def test_invalid_status_rejected_by_full_clean():
    org = Organisation(name="Acme", slug="acme", status="bogus")
    with pytest.raises(ValidationError):
        org.full_clean()


@pytest.mark.django_db
def test_invalid_status_rejected_by_database_constraint():
    org = Organisation.objects.create(name="Acme", slug="acme")
    # .update() bypasses model validation and choices, so this reaches the DB
    # CheckConstraint directly.
    with pytest.raises(IntegrityError), transaction.atomic():
        Organisation.objects.filter(pk=org.pk).update(status="bogus")


@pytest.mark.django_db
def test_blank_name_rejected_by_full_clean():
    org = Organisation(name="", slug="acme")
    with pytest.raises(ValidationError):
        org.full_clean()


@pytest.mark.django_db
def test_blank_slug_rejected_by_full_clean():
    org = Organisation(name="Acme", slug="")
    with pytest.raises(ValidationError):
        org.full_clean()


@pytest.mark.django_db
def test_created_by_is_set_null_when_user_deleted():
    user = _make_user()
    org = Organisation.objects.create(name="Acme", slug="acme", created_by=user)
    assert org.created_by_id == user.pk
    user.delete()
    org.refresh_from_db()
    assert org.created_by_id is None
    assert Organisation.objects.filter(pk=org.pk).exists()


@pytest.mark.django_db
def test_status_transitions_do_not_delete_the_row():
    org = Organisation.objects.create(name="Acme", slug="acme")
    org.status = "closed"
    org.save(update_fields=["status"])
    org.refresh_from_db()
    assert org.status == "closed"
    assert Organisation.objects.filter(pk=org.pk).exists()
