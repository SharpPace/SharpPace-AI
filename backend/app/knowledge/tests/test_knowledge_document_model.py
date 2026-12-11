"""Task 4.06 — KnowledgeDocument model tests.

Written before verification (CLAUDE.md section 4, step 4). The model already
exists in `knowledge/models.py` (incorporated for 4.04) and the composite FKs
come from migration 0002 (applied for 4.05), so most cases pass immediately;
they verify the incorporated model against the approved design rather than
driving new code.

Decisions these tests encode (source: docs/engineering/proposals/
phase-07-consolidated-proposal.md section 4.2 `KnowledgeDocument` and section 3
P7-OD1/P7-OD5, awaiting project-owner approval for 4.06):

- KD1: `KnowledgeDocument` inherits `core.tenancy.TenantOwnedModel`.
- KD2: `source` FK: CASCADE, related_name `documents`, `db_constraint=False` at
  the Django layer; tenant consistency is the OB-2 composite FK (migration 0002).
- KD3: `file_name` required (max 255); `mime_type` optional (max 100, default "").
- KD4: `file_size` is a PositiveBigIntegerField, default 0.
- KD5: `content_sha256` is a CharField(max_length=64) — the hash digest only.
- KD6: `storage_key` is an opaque reference (max 1024, blank default ""); the DB
  never holds file bytes or raw filenames (P7-OD1).
- KD7: `processing_state` has eight values (pending, extracting, chunking,
  embedding, available, failed, superseded, deleted), default pending; a DB
  CheckConstraint `kdoc_state_valid` rejects any other value.
- KD8: `uploaded_by` is a nullable SET_NULL FK to AUTH_USER_MODEL (provenance).
- KD9: active-only SHA dedup — `kdoc_org_src_sha_active_unique` forbids two rows
  with the same (organisation, source, content_sha256) UNLESS a row is
  superseded, failed or deleted. A new upload with the same hash is allowed once
  the old one is superseded (P7-OD5 edit flow).
- KD10: `kdoc_org_id_key` unique (organisation, id); index
  `kdoc_org_src_state_idx`; `Meta.ordering = ["-created_at"]`.
- KD11: `save()`/`clean()` reject a source from another organisation.

Unit cases need no database. Cases marked `django_db` need PostgreSQL.

Host-side run (from the repo root): scripts/run-backend-tests.ps1 knowledge/tests/test_knowledge_document_model.py
"""

import uuid

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import CheckConstraint, UniqueConstraint

from core.models import BaseModel
from core.tenancy import TenantManager, TenantOwnedModel
from knowledge.models import KnowledgeBase, KnowledgeDocument, KnowledgeSource
from knowledge.tests.helpers import make_org, make_user

SHA = "a" * 64


def _constraint(name):
    for constraint in KnowledgeDocument._meta.constraints:
        if constraint.name == name:
            return constraint
    raise AssertionError(f"constraint {name!r} is missing from KnowledgeDocument.Meta")


def _make_source(organisation, name="Uploads"):
    kb = KnowledgeBase.objects.create(organisation=organisation, name=f"KB for {name}")
    return KnowledgeSource.objects.create(
        organisation=organisation, knowledge_base=kb, source_type="document", name=name
    )


def _make_document(organisation, source, **overrides):
    fields = {
        "organisation": organisation,
        "source": source,
        "file_name": "returns.pdf",
        "mime_type": "application/pdf",
        "file_size": 1024,
        "content_sha256": SHA,
        "storage_key": "knowledge/org/src/doc",
    }
    fields.update(overrides)
    return KnowledgeDocument.objects.create(**fields)


# --- Model configuration (unit, no database) -------------------------------


@pytest.mark.unit
def test_model_lives_in_knowledge_app():
    assert KnowledgeDocument._meta.app_label == "knowledge"


@pytest.mark.unit
def test_inherits_tenant_owned_base():
    # KD1
    assert issubclass(KnowledgeDocument, TenantOwnedModel)
    assert issubclass(KnowledgeDocument, BaseModel)
    assert isinstance(KnowledgeDocument._default_manager, TenantManager)


@pytest.mark.unit
def test_public_id_is_unique_non_editable_uuid():
    public_id = KnowledgeDocument._meta.get_field("public_id")
    assert public_id.unique is True
    assert public_id.editable is False
    assert public_id.default is uuid.uuid4


@pytest.mark.unit
def test_source_fk_cascades_with_documents_related_name():
    # KD2
    field = KnowledgeDocument._meta.get_field("source")
    assert field.remote_field.on_delete.__name__ == "CASCADE"
    assert field.remote_field.related_name == "documents"
    assert field.db_constraint is False
    assert field.related_model is KnowledgeSource


@pytest.mark.unit
def test_file_name_and_mime_type_fields():
    # KD3
    file_name = KnowledgeDocument._meta.get_field("file_name")
    assert file_name.max_length == 255
    assert file_name.blank is False
    mime_type = KnowledgeDocument._meta.get_field("mime_type")
    assert mime_type.max_length == 100
    assert mime_type.blank is True
    assert mime_type.default == ""


@pytest.mark.unit
def test_file_size_is_positive_big_integer_default_zero():
    # KD4
    field = KnowledgeDocument._meta.get_field("file_size")
    assert field.get_internal_type() == "PositiveBigIntegerField"
    assert field.default == 0


@pytest.mark.unit
def test_content_sha256_is_fixed_width_char():
    # KD5
    field = KnowledgeDocument._meta.get_field("content_sha256")
    assert field.max_length == 64


@pytest.mark.unit
def test_storage_key_is_opaque_reference():
    # KD6: a reference, never the bytes; blank until storage is written.
    field = KnowledgeDocument._meta.get_field("storage_key")
    assert field.max_length == 1024
    assert field.blank is True
    assert field.default == ""


@pytest.mark.unit
def test_processing_state_has_eight_values_defaulting_to_pending():
    # KD7
    field = KnowledgeDocument._meta.get_field("processing_state")
    assert field.default == "pending"
    assert {value for value, _label in field.choices} == {
        "pending",
        "extracting",
        "chunking",
        "embedding",
        "available",
        "failed",
        "superseded",
        "deleted",
    }


@pytest.mark.unit
def test_uploaded_by_is_nullable_set_null_user_fk():
    # KD8
    field = KnowledgeDocument._meta.get_field("uploaded_by")
    assert field.null is True
    assert field.blank is True
    assert field.remote_field.on_delete.__name__ == "SET_NULL"
    assert field.related_model == get_user_model()


@pytest.mark.unit
def test_constraints_are_named_and_present():
    # KD9, KD10
    sha_unique = _constraint("kdoc_org_src_sha_active_unique")
    assert isinstance(sha_unique, UniqueConstraint)
    assert sha_unique.condition is not None
    assert isinstance(_constraint("kdoc_org_id_key"), UniqueConstraint)
    assert isinstance(_constraint("kdoc_state_valid"), CheckConstraint)


@pytest.mark.unit
def test_index_and_ordering():
    # KD10
    index_names = {index.name for index in KnowledgeDocument._meta.indexes}
    assert "kdoc_org_src_state_idx" in index_names
    assert KnowledgeDocument._meta.ordering == ["-created_at"]


@pytest.mark.unit
def test_clean_rejects_source_from_another_organisation():
    # KD11: in-memory check.
    source = KnowledgeSource(id=5, organisation_id=2, name="Foreign", source_type="document")
    document = KnowledgeDocument(
        organisation_id=1, source=source, file_name="x.pdf", content_sha256=SHA
    )
    with pytest.raises(ValidationError):
        document.clean()


# --- Database behaviour (needs PostgreSQL) ----------------------------------


@pytest.mark.django_db
def test_defaults_are_applied_on_create():
    organisation = make_org()
    document = KnowledgeDocument.objects.create(
        organisation=organisation,
        source=_make_source(organisation),
        file_name="faq.txt",
        content_sha256=SHA,
    )
    document.refresh_from_db()
    assert document.processing_state == "pending"
    assert document.mime_type == ""
    assert document.file_size == 0
    assert document.storage_key == ""
    assert document.uploaded_by is None
    assert document.public_id is not None


@pytest.mark.django_db
def test_invalid_processing_state_rejected_by_check_constraint():
    organisation = make_org()
    document = _make_document(organisation, _make_source(organisation))
    with pytest.raises(IntegrityError), transaction.atomic():
        KnowledgeDocument.objects.filter(pk=document.pk).update(processing_state="archived")


@pytest.mark.django_db
def test_duplicate_active_hash_in_same_source_is_rejected():
    # KD9
    organisation = make_org()
    source = _make_source(organisation)
    _make_document(organisation, source)
    with pytest.raises(IntegrityError), transaction.atomic():
        _make_document(organisation, source, file_name="returns-copy.pdf")


@pytest.mark.django_db
def test_superseded_document_frees_the_hash_for_a_new_upload():
    # KD9 / P7-OD5 edit flow: supersede the old row, then re-upload the same hash.
    organisation = make_org()
    source = _make_source(organisation)
    old = _make_document(organisation, source)
    KnowledgeDocument.objects.filter(pk=old.pk).update(processing_state="superseded")
    replacement = _make_document(organisation, source, file_name="returns-v2.pdf")
    assert replacement.processing_state == "pending"
    assert replacement.pk != old.pk


@pytest.mark.django_db
def test_same_hash_allowed_in_different_sources():
    organisation = make_org()
    first_source = _make_source(organisation, name="Source A")
    second_source = _make_source(organisation, name="Source B")
    _make_document(organisation, first_source)
    other = _make_document(organisation, second_source)
    assert other.content_sha256 == SHA


@pytest.mark.django_db
def test_save_rejects_source_from_another_organisation():
    # KD11
    first_org = make_org(name="Acme Retail", slug="acme-retail")
    second_org = make_org(name="Beta Goods", slug="beta-goods")
    foreign_source = _make_source(second_org, name="Beta uploads")
    document = KnowledgeDocument(
        organisation=first_org, source=foreign_source, file_name="x.pdf", content_sha256=SHA
    )
    with pytest.raises(ValidationError):
        document.save()


@pytest.mark.django_db
def test_raw_update_to_foreign_source_blocked_by_composite_fk():
    # KD2 / OB-2 composite FK (migration 0002).
    first_org = make_org(name="Acme Retail", slug="acme-retail")
    second_org = make_org(name="Beta Goods", slug="beta-goods")
    own_source = _make_source(first_org, name="Own uploads")
    foreign_source = _make_source(second_org, name="Beta uploads")
    document = _make_document(first_org, own_source)
    with pytest.raises(IntegrityError), transaction.atomic():
        KnowledgeDocument.objects.filter(pk=document.pk).update(source=foreign_source)


@pytest.mark.django_db
def test_deleting_source_cascades_to_its_documents():
    organisation = make_org()
    source = _make_source(organisation)
    _make_document(organisation, source)
    source.delete()
    assert KnowledgeDocument.objects.count() == 0


@pytest.mark.django_db
def test_deleting_uploader_nulls_provenance_without_deleting_document():
    organisation = make_org()
    uploader = make_user()
    document = _make_document(organisation, _make_source(organisation), uploaded_by=uploader)
    uploader.delete()
    document.refresh_from_db()
    assert document.uploaded_by_id is None
    assert KnowledgeDocument.objects.filter(pk=document.pk).exists()


@pytest.mark.django_db
def test_documents_are_scoped_to_their_organisation():
    first_org = make_org(name="Acme Retail", slug="acme-retail")
    second_org = make_org(name="Beta Goods", slug="beta-goods")
    _make_document(first_org, _make_source(first_org, name="A"), file_name="acme.pdf")
    _make_document(second_org, _make_source(second_org, name="B"), file_name="beta.pdf")
    names = set(
        KnowledgeDocument.objects.for_organisation(first_org).values_list("file_name", flat=True)
    )
    assert names == {"acme.pdf"}
