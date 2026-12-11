"""Task 4.05 — KnowledgeSource model tests.

Written before the implementation (CLAUDE.md section 4, step 4). The model
already exists in `knowledge/models.py` (incorporated for 4.04), so the import
succeeds. Cases that depend on behaviour not yet proven by the code, or on the
composite foreign key from migration 0002, are expected to fail until that
behaviour is in place. Those are the red cases.

Decisions these tests encode (source: docs/engineering/proposals/
phase-07-consolidated-proposal.md section 4.2 `KnowledgeSource`, awaiting
project-owner approval for 4.05):

- KS1: `KnowledgeSource` inherits `core.tenancy.TenantOwnedModel`.
- KS2: `knowledge_base` FK: CASCADE, related_name `sources`, `db_constraint=False`
  at the Django layer. Tenant consistency comes from the OB-2 composite FK in
  migration 0002 (red until that migration is applied).
- KS3: `source_type` is website, document or manual (no other values).
- KS4: `status` is active or archived, default active.
- KS5: `refresh_status` is never, queued, processing, succeeded or failed,
  default never.
- KS6: `display_title` defaults to `name` when left blank on save.
- KS7: `config` is a JSON object, default `{}`.
- KS8: `domain_verified_at` is nullable (set only by the Slice B crawl flow).
- KS9: `last_error` and `warning_message` default to empty text.
- KS10: `save()` and `clean()` refuse a knowledge base from another
  organisation (ValidationError), before the database is asked.
- KS11: Constraints `ksource_org_id_key`, `ksource_type_valid`,
  `ksource_status_valid`, `ksource_refresh_valid`; indexes `ksource_org_kb_idx`
  and `ksource_org_status_idx`; `Meta.ordering = ["name"]`.

Unit cases need no database. Cases marked `django_db` need PostgreSQL.

Host-side run (from the repo root): scripts/run-backend-tests.ps1 knowledge/tests/test_knowledge_source_model.py
"""

import uuid

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import CheckConstraint, UniqueConstraint

from core.models import BaseModel
from core.tenancy import TenantManager, TenantOwnedModel
from knowledge.models import KnowledgeBase, KnowledgeSource
from knowledge.tests.helpers import make_org, make_user


def _constraint(name):
    for constraint in KnowledgeSource._meta.constraints:
        if constraint.name == name:
            return constraint
    raise AssertionError(f"constraint {name!r} is missing from KnowledgeSource.Meta")


def _make_kb(organisation, name="Returns policy"):
    return KnowledgeBase.objects.create(organisation=organisation, name=name)


# --- Model configuration (unit, no database) -------------------------------


@pytest.mark.unit
def test_model_lives_in_knowledge_app():
    assert KnowledgeSource._meta.app_label == "knowledge"


@pytest.mark.unit
def test_inherits_tenant_owned_base():
    # KS1
    assert issubclass(KnowledgeSource, TenantOwnedModel)
    assert issubclass(KnowledgeSource, BaseModel)
    assert isinstance(KnowledgeSource._default_manager, TenantManager)


@pytest.mark.unit
def test_public_id_is_unique_non_editable_uuid():
    public_id = KnowledgeSource._meta.get_field("public_id")
    assert public_id.unique is True
    assert public_id.editable is False
    assert public_id.default is uuid.uuid4


@pytest.mark.unit
def test_knowledge_base_fk_cascades_with_sources_related_name():
    # KS2: Django-layer FK; tenant consistency is enforced by the composite FK.
    field = KnowledgeSource._meta.get_field("knowledge_base")
    assert field.remote_field.on_delete.__name__ == "CASCADE"
    assert field.remote_field.related_name == "sources"
    assert field.db_constraint is False
    assert field.related_model is KnowledgeBase


@pytest.mark.unit
def test_source_type_choices_are_exactly_website_document_manual():
    # KS3
    field = KnowledgeSource._meta.get_field("source_type")
    assert {value for value, _label in field.choices} == {"website", "document", "manual"}


@pytest.mark.unit
def test_status_defaults_to_active_and_allows_archived():
    # KS4
    field = KnowledgeSource._meta.get_field("status")
    assert field.default == "active"
    assert {value for value, _label in field.choices} == {"active", "archived"}


@pytest.mark.unit
def test_refresh_status_defaults_to_never_with_five_states():
    # KS5
    field = KnowledgeSource._meta.get_field("refresh_status")
    assert field.default == "never"
    assert {value for value, _label in field.choices} == {
        "never",
        "queued",
        "processing",
        "succeeded",
        "failed",
    }


@pytest.mark.unit
def test_config_is_json_object_defaulting_to_empty_dict():
    # KS7
    field = KnowledgeSource._meta.get_field("config")
    assert field.get_internal_type() == "JSONField"
    assert field.default is dict


@pytest.mark.unit
def test_domain_verified_at_is_nullable():
    # KS8
    field = KnowledgeSource._meta.get_field("domain_verified_at")
    assert field.null is True
    assert field.blank is True


@pytest.mark.unit
def test_error_and_warning_fields_default_to_blank_text():
    # KS9
    for field_name in ("last_error", "warning_message", "original_location"):
        field = KnowledgeSource._meta.get_field(field_name)
        assert field.blank is True
        assert field.default == ""


@pytest.mark.unit
def test_display_title_is_blank_by_default_and_max_255():
    field = KnowledgeSource._meta.get_field("display_title")
    assert field.blank is True
    assert field.default == ""
    assert field.max_length == 255


@pytest.mark.unit
def test_constraints_are_named_and_present():
    # KS11
    assert isinstance(_constraint("ksource_org_id_key"), UniqueConstraint)
    for name in ("ksource_type_valid", "ksource_status_valid", "ksource_refresh_valid"):
        assert isinstance(_constraint(name), CheckConstraint)


@pytest.mark.unit
def test_indexes_and_ordering():
    # KS11
    index_names = {index.name for index in KnowledgeSource._meta.indexes}
    assert {"ksource_org_kb_idx", "ksource_org_status_idx"} <= index_names
    assert KnowledgeSource._meta.ordering == ["name"]


@pytest.mark.unit
def test_clean_rejects_knowledge_base_from_another_organisation():
    # KS10: in-memory check, no database needed.
    kb = KnowledgeBase(id=7, organisation_id=2, name="Other tenant")
    source = KnowledgeSource(
        organisation_id=1, knowledge_base=kb, name="Mine", source_type="manual"
    )
    with pytest.raises(ValidationError):
        source.clean()


# --- Database behaviour (needs PostgreSQL) ----------------------------------


@pytest.mark.django_db
def test_display_title_defaults_to_name_on_save():
    # KS6
    organisation = make_org()
    source = KnowledgeSource.objects.create(
        organisation=organisation,
        knowledge_base=_make_kb(organisation),
        source_type="manual",
        name="Refund rules",
    )
    source.refresh_from_db()
    assert source.display_title == "Refund rules"


@pytest.mark.django_db
def test_explicit_display_title_is_kept():
    organisation = make_org()
    source = KnowledgeSource.objects.create(
        organisation=organisation,
        knowledge_base=_make_kb(organisation),
        source_type="manual",
        name="internal_refund_v3",
        display_title="Refund policy",
    )
    source.refresh_from_db()
    assert source.display_title == "Refund policy"


@pytest.mark.django_db
def test_defaults_are_applied_on_create():
    organisation = make_org()
    source = KnowledgeSource.objects.create(
        organisation=organisation,
        knowledge_base=_make_kb(organisation),
        source_type="document",
        name="Catalogue",
    )
    source.refresh_from_db()
    assert source.status == "active"
    assert source.refresh_status == "never"
    assert source.config == {}
    assert source.domain_verified_at is None
    assert source.last_successful_processing_at is None
    assert source.last_error == ""
    assert source.warning_message == ""


@pytest.mark.django_db
def test_config_round_trips_as_json():
    organisation = make_org()
    payload = {"max_bytes": 5242880, "allowed": ["pdf", "docx"]}
    source = KnowledgeSource.objects.create(
        organisation=organisation,
        knowledge_base=_make_kb(organisation),
        source_type="document",
        name="Uploads",
        config=payload,
    )
    source.refresh_from_db()
    assert source.config == payload


@pytest.mark.django_db
def test_invalid_source_type_rejected_by_database_check_constraint():
    organisation = make_org()
    source = KnowledgeSource.objects.create(
        organisation=organisation,
        knowledge_base=_make_kb(organisation),
        source_type="manual",
        name="Typed",
    )
    with pytest.raises(IntegrityError), transaction.atomic():
        KnowledgeSource.objects.filter(pk=source.pk).update(source_type="ftp")


@pytest.mark.django_db
def test_invalid_refresh_status_rejected_by_database_check_constraint():
    organisation = make_org()
    source = KnowledgeSource.objects.create(
        organisation=organisation,
        knowledge_base=_make_kb(organisation),
        source_type="manual",
        name="Refresh",
    )
    with pytest.raises(IntegrityError), transaction.atomic():
        KnowledgeSource.objects.filter(pk=source.pk).update(refresh_status="running")


@pytest.mark.django_db
def test_invalid_status_rejected_by_database_check_constraint():
    organisation = make_org()
    source = KnowledgeSource.objects.create(
        organisation=organisation,
        knowledge_base=_make_kb(organisation),
        source_type="manual",
        name="Status",
    )
    with pytest.raises(IntegrityError), transaction.atomic():
        KnowledgeSource.objects.filter(pk=source.pk).update(status="deleted")


@pytest.mark.django_db
def test_save_rejects_knowledge_base_from_another_organisation():
    # KS10: the ORM-level guard fires before the database.
    first_org = make_org(name="Acme Retail", slug="acme-retail")
    second_org = make_org(name="Beta Goods", slug="beta-goods")
    foreign_kb = _make_kb(second_org, name="Beta policy")
    source = KnowledgeSource(
        organisation=first_org,
        knowledge_base=foreign_kb,
        source_type="manual",
        name="Crossed",
    )
    with pytest.raises(ValidationError):
        source.save()


@pytest.mark.django_db
def test_raw_update_to_foreign_knowledge_base_is_blocked_by_composite_fk():
    # KS2 / OB-2 composite FK (migration 0002). Red until 0002 is applied:
    # without it, the database accepts a source whose knowledge base belongs
    # to another organisation.
    first_org = make_org(name="Acme Retail", slug="acme-retail")
    second_org = make_org(name="Beta Goods", slug="beta-goods")
    own_kb = _make_kb(first_org, name="Own policy")
    foreign_kb = _make_kb(second_org, name="Beta policy")
    source = KnowledgeSource.objects.create(
        organisation=first_org,
        knowledge_base=own_kb,
        source_type="manual",
        name="Stays mine",
    )
    with pytest.raises(IntegrityError), transaction.atomic():
        KnowledgeSource.objects.filter(pk=source.pk).update(knowledge_base=foreign_kb)


@pytest.mark.django_db
def test_sources_are_scoped_to_their_organisation():
    first_org = make_org(name="Acme Retail", slug="acme-retail")
    second_org = make_org(name="Beta Goods", slug="beta-goods")
    KnowledgeSource.objects.create(
        organisation=first_org,
        knowledge_base=_make_kb(first_org, name="A"),
        source_type="manual",
        name="Acme source",
    )
    KnowledgeSource.objects.create(
        organisation=second_org,
        knowledge_base=_make_kb(second_org, name="B"),
        source_type="manual",
        name="Beta source",
    )
    names = set(KnowledgeSource.objects.for_organisation(first_org).values_list("name", flat=True))
    assert names == {"Acme source"}


@pytest.mark.django_db
def test_archived_source_keeps_its_row_and_history():
    organisation = make_org()
    source = KnowledgeSource.objects.create(
        organisation=organisation,
        knowledge_base=_make_kb(organisation),
        source_type="website",
        name="Old site",
        status="archived",
    )
    source.refresh_from_db()
    assert source.status == "archived"
    assert KnowledgeSource.objects.filter(pk=source.pk).exists()


@pytest.mark.django_db
def test_deleting_knowledge_base_cascades_to_its_sources():
    organisation = make_org()
    kb = _make_kb(organisation)
    KnowledgeSource.objects.create(
        organisation=organisation, knowledge_base=kb, source_type="manual", name="Child"
    )
    kb.delete()
    assert KnowledgeSource.objects.count() == 0


@pytest.mark.django_db
def test_creator_and_updater_are_nullable_provenance():
    organisation = make_org()
    author = make_user()
    source = KnowledgeSource.objects.create(
        organisation=organisation,
        knowledge_base=_make_kb(organisation),
        source_type="manual",
        name="Provenance",
        created_by=author,
    )
    source.refresh_from_db()
    assert source.created_by_id == author.id
    assert source.updated_by_id is None
