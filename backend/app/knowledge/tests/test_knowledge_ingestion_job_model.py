"""Task 4.07 — KnowledgeIngestionJob model tests.

Written before verification (CLAUDE.md section 4, step 4). The model exists in
`knowledge/models.py` (incorporated for 4.04) and the composite FKs come from
migration 0002 (applied for 4.05), so these cases verify the incorporated model
against the approved design.

Decisions these tests encode (source: docs/engineering/proposals/
phase-07-consolidated-proposal.md section 4.2 `KnowledgeIngestionJob`, awaiting
project-owner approval for 4.07):

- KJ1: `KnowledgeIngestionJob` inherits `core.tenancy.TenantOwnedModel`.
- KJ2: `source` FK CASCADE, related_name `ingestion_jobs`, `db_constraint=False`.
- KJ3: `document` FK is nullable (website/manual jobs have none), CASCADE,
  related_name `ingestion_jobs`, `db_constraint=False`.
- KJ4: three per-stage status fields (extraction/chunking/embedding), each a
  StageStatus (pending, running, succeeded, failed, skipped), default pending;
  one DB CheckConstraint per field.
- KJ5: `processing_version` PositiveIntegerField default 1; CheckConstraint
  `kjob_version_gte_1` enforces >= 1.
- KJ6: counters `pages_processed`, `pages_failed`, `chunk_count` default 0.
- KJ7: outbox/heartbeat timestamps `dispatched_at`, `last_heartbeat_at`,
  `started_at`, `completed_at` are all nullable.
- KJ8: `idempotency_key` partial unique per organisation — unique when set,
  many rows may share the empty default (`kjob_org_idem_unique`).
- KJ9: tenant/consistency — source and document must share the job's
  organisation, and the document (when present) must belong to the job's source
  (`job.document.source == job.source`).
- KJ10: indexes `kjob_org_source_idx` and the `kjob_outbox_idx` on
  `dispatched_at`; `Meta.ordering = ["-created_at"]`.

Unit cases need no database. Cases marked `django_db` need PostgreSQL.

Host-side run (from the repo root): scripts/run-backend-tests.ps1 knowledge/tests/test_knowledge_ingestion_job_model.py
"""

import uuid

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import CheckConstraint, UniqueConstraint
from django.utils import timezone

from core.models import BaseModel
from core.tenancy import TenantManager, TenantOwnedModel
from knowledge.models import (
    KnowledgeBase,
    KnowledgeDocument,
    KnowledgeIngestionJob,
    KnowledgeSource,
)
from knowledge.tests.helpers import make_org, make_user

STAGE_VALUES = {"pending", "running", "succeeded", "failed", "skipped"}
SHA = "b" * 64


def _constraint(name):
    for constraint in KnowledgeIngestionJob._meta.constraints:
        if constraint.name == name:
            return constraint
    raise AssertionError(f"constraint {name!r} is missing from KnowledgeIngestionJob.Meta")


def _make_source(organisation, name="Uploads"):
    kb = KnowledgeBase.objects.create(organisation=organisation, name=f"KB for {name}")
    return KnowledgeSource.objects.create(
        organisation=organisation, knowledge_base=kb, source_type="document", name=name
    )


def _make_document(organisation, source, content_sha256=SHA):
    return KnowledgeDocument.objects.create(
        organisation=organisation,
        source=source,
        file_name="returns.pdf",
        content_sha256=content_sha256,
    )


# --- Model configuration (unit, no database) -------------------------------


@pytest.mark.unit
def test_model_lives_in_knowledge_app():
    assert KnowledgeIngestionJob._meta.app_label == "knowledge"


@pytest.mark.unit
def test_inherits_tenant_owned_base():
    # KJ1
    assert issubclass(KnowledgeIngestionJob, TenantOwnedModel)
    assert issubclass(KnowledgeIngestionJob, BaseModel)
    assert isinstance(KnowledgeIngestionJob._default_manager, TenantManager)


@pytest.mark.unit
def test_public_id_is_unique_non_editable_uuid():
    public_id = KnowledgeIngestionJob._meta.get_field("public_id")
    assert public_id.unique is True
    assert public_id.editable is False
    assert public_id.default is uuid.uuid4


@pytest.mark.unit
def test_source_fk_cascades_and_is_required():
    # KJ2
    field = KnowledgeIngestionJob._meta.get_field("source")
    assert field.remote_field.on_delete.__name__ == "CASCADE"
    assert field.remote_field.related_name == "ingestion_jobs"
    assert field.db_constraint is False
    assert field.null is False
    assert field.related_model is KnowledgeSource


@pytest.mark.unit
def test_document_fk_is_nullable_cascade():
    # KJ3
    field = KnowledgeIngestionJob._meta.get_field("document")
    assert field.null is True
    assert field.blank is True
    assert field.remote_field.on_delete.__name__ == "CASCADE"
    assert field.db_constraint is False
    assert field.related_model is KnowledgeDocument


@pytest.mark.unit
def test_three_stage_status_fields_default_pending_with_full_choices():
    # KJ4
    for field_name in ("extraction_status", "chunking_status", "embedding_status"):
        field = KnowledgeIngestionJob._meta.get_field(field_name)
        assert field.default == "pending"
        assert {value for value, _label in field.choices} == STAGE_VALUES


@pytest.mark.unit
def test_processing_version_default_and_counters():
    # KJ5, KJ6
    version = KnowledgeIngestionJob._meta.get_field("processing_version")
    assert version.get_internal_type() == "PositiveIntegerField"
    assert version.default == 1
    for field_name in ("pages_processed", "pages_failed", "chunk_count"):
        field = KnowledgeIngestionJob._meta.get_field(field_name)
        assert field.get_internal_type() == "PositiveIntegerField"
        assert field.default == 0


@pytest.mark.unit
def test_outbox_and_heartbeat_timestamps_are_nullable():
    # KJ7
    for field_name in ("dispatched_at", "last_heartbeat_at", "started_at", "completed_at"):
        field = KnowledgeIngestionJob._meta.get_field(field_name)
        assert field.null is True
        assert field.blank is True


@pytest.mark.unit
def test_idempotency_key_defaults_blank():
    # KJ8
    field = KnowledgeIngestionJob._meta.get_field("idempotency_key")
    assert field.max_length == 255
    assert field.blank is True
    assert field.default == ""


@pytest.mark.unit
def test_constraints_are_named_and_present():
    # KJ4, KJ5, KJ8
    for name in ("kjob_extraction_valid", "kjob_chunking_valid", "kjob_embedding_valid"):
        assert isinstance(_constraint(name), CheckConstraint)
    assert isinstance(_constraint("kjob_version_gte_1"), CheckConstraint)
    idem = _constraint("kjob_org_idem_unique")
    assert isinstance(idem, UniqueConstraint)
    assert idem.condition is not None


@pytest.mark.unit
def test_indexes_and_ordering():
    # KJ10
    index_names = {index.name for index in KnowledgeIngestionJob._meta.indexes}
    assert {"kjob_org_source_idx", "kjob_outbox_idx"} <= index_names
    assert KnowledgeIngestionJob._meta.ordering == ["-created_at"]


@pytest.mark.unit
def test_clean_rejects_document_from_a_different_source():
    # KJ9: job.document.source must equal job.source.
    source_a = KnowledgeSource(id=1, organisation_id=1, name="A", source_type="document")
    source_b = KnowledgeSource(id=2, organisation_id=1, name="B", source_type="document")
    document = KnowledgeDocument(
        id=9, organisation_id=1, source=source_b, file_name="x.pdf", content_sha256=SHA
    )
    job = KnowledgeIngestionJob(organisation_id=1, source=source_a, document=document)
    with pytest.raises(ValidationError):
        job.clean()


# --- Database behaviour (needs PostgreSQL) ----------------------------------


@pytest.mark.django_db
def test_defaults_are_applied_on_create():
    organisation = make_org()
    job = KnowledgeIngestionJob.objects.create(
        organisation=organisation, source=_make_source(organisation)
    )
    job.refresh_from_db()
    assert job.processing_version == 1
    assert job.extraction_status == "pending"
    assert job.chunking_status == "pending"
    assert job.embedding_status == "pending"
    assert job.pages_processed == 0
    assert job.pages_failed == 0
    assert job.chunk_count == 0
    assert job.idempotency_key == ""
    assert job.dispatched_at is None
    assert job.last_heartbeat_at is None


@pytest.mark.django_db
@pytest.mark.parametrize(
    "field_name",
    ["extraction_status", "chunking_status", "embedding_status"],
)
def test_invalid_stage_status_rejected_by_check_constraint(field_name):
    # KJ4
    organisation = make_org()
    job = KnowledgeIngestionJob.objects.create(
        organisation=organisation, source=_make_source(organisation)
    )
    with pytest.raises(IntegrityError), transaction.atomic():
        KnowledgeIngestionJob.objects.filter(pk=job.pk).update(**{field_name: "queued"})


@pytest.mark.django_db
def test_processing_version_zero_rejected_by_check_constraint():
    # KJ5
    organisation = make_org()
    job = KnowledgeIngestionJob.objects.create(
        organisation=organisation, source=_make_source(organisation)
    )
    with pytest.raises(IntegrityError), transaction.atomic():
        KnowledgeIngestionJob.objects.filter(pk=job.pk).update(processing_version=0)


@pytest.mark.django_db
def test_duplicate_idempotency_key_in_same_org_is_rejected():
    # KJ8
    organisation = make_org()
    source = _make_source(organisation)
    KnowledgeIngestionJob.objects.create(
        organisation=organisation, source=source, idempotency_key="refresh-2026-12-10"
    )
    with pytest.raises(IntegrityError), transaction.atomic():
        KnowledgeIngestionJob.objects.create(
            organisation=organisation, source=source, idempotency_key="refresh-2026-12-10"
        )


@pytest.mark.django_db
def test_blank_idempotency_keys_do_not_collide():
    # KJ8: the partial condition excludes the empty default.
    organisation = make_org()
    source = _make_source(organisation)
    KnowledgeIngestionJob.objects.create(organisation=organisation, source=source)
    second = KnowledgeIngestionJob.objects.create(organisation=organisation, source=source)
    assert second.idempotency_key == ""
    assert KnowledgeIngestionJob.objects.filter(organisation=organisation).count() == 2


@pytest.mark.django_db
def test_same_idempotency_key_allowed_in_different_orgs():
    first_org = make_org(name="Acme Retail", slug="acme-retail")
    second_org = make_org(name="Beta Goods", slug="beta-goods")
    KnowledgeIngestionJob.objects.create(
        organisation=first_org, source=_make_source(first_org), idempotency_key="run-1"
    )
    other = KnowledgeIngestionJob.objects.create(
        organisation=second_org, source=_make_source(second_org), idempotency_key="run-1"
    )
    assert other.organisation_id == second_org.id


@pytest.mark.django_db
def test_document_from_another_source_rejected_on_save():
    # KJ9
    organisation = make_org()
    source_a = _make_source(organisation, name="Source A")
    source_b = _make_source(organisation, name="Source B")
    document_b = _make_document(organisation, source_b)
    job = KnowledgeIngestionJob(organisation=organisation, source=source_a, document=document_b)
    with pytest.raises(ValidationError):
        job.save()


@pytest.mark.django_db
def test_matching_document_is_accepted():
    # KJ9 happy path: document belongs to the job's source.
    organisation = make_org()
    source = _make_source(organisation)
    document = _make_document(organisation, source)
    job = KnowledgeIngestionJob.objects.create(
        organisation=organisation, source=source, document=document
    )
    job.refresh_from_db()
    assert job.document_id == document.id


@pytest.mark.django_db
def test_website_job_has_no_document():
    organisation = make_org()
    source = _make_source(organisation, name="Website")
    job = KnowledgeIngestionJob.objects.create(organisation=organisation, source=source)
    assert job.document_id is None


@pytest.mark.django_db
def test_save_rejects_source_from_another_organisation():
    # KJ9
    first_org = make_org(name="Acme Retail", slug="acme-retail")
    second_org = make_org(name="Beta Goods", slug="beta-goods")
    foreign_source = _make_source(second_org, name="Beta uploads")
    job = KnowledgeIngestionJob(organisation=first_org, source=foreign_source)
    with pytest.raises(ValidationError):
        job.save()


@pytest.mark.django_db
def test_raw_update_to_foreign_source_blocked_by_composite_fk():
    # KJ2 / OB-2 composite FK (migration 0002).
    first_org = make_org(name="Acme Retail", slug="acme-retail")
    second_org = make_org(name="Beta Goods", slug="beta-goods")
    own_source = _make_source(first_org, name="Own")
    foreign_source = _make_source(second_org, name="Beta")
    job = KnowledgeIngestionJob.objects.create(organisation=first_org, source=own_source)
    with pytest.raises(IntegrityError), transaction.atomic():
        KnowledgeIngestionJob.objects.filter(pk=job.pk).update(source=foreign_source)


@pytest.mark.django_db
def test_outbox_and_heartbeat_timestamps_round_trip():
    # KJ7
    organisation = make_org()
    now = timezone.now()
    job = KnowledgeIngestionJob.objects.create(
        organisation=organisation,
        source=_make_source(organisation),
        dispatched_at=now,
        last_heartbeat_at=now,
    )
    job.refresh_from_db()
    assert job.dispatched_at is not None
    assert job.last_heartbeat_at is not None


@pytest.mark.django_db
def test_deleting_source_cascades_to_its_jobs():
    organisation = make_org()
    source = _make_source(organisation)
    KnowledgeIngestionJob.objects.create(organisation=organisation, source=source)
    source.delete()
    assert KnowledgeIngestionJob.objects.count() == 0


@pytest.mark.django_db
def test_deleting_document_cascades_to_its_jobs():
    organisation = make_org()
    source = _make_source(organisation)
    document = _make_document(organisation, source)
    KnowledgeIngestionJob.objects.create(
        organisation=organisation, source=source, document=document
    )
    document.delete()
    assert KnowledgeIngestionJob.objects.count() == 0


@pytest.mark.django_db
def test_creator_is_nullable_provenance():
    organisation = make_org()
    author = make_user()
    job = KnowledgeIngestionJob.objects.create(
        organisation=organisation, source=_make_source(organisation), created_by=author
    )
    author.delete()
    job.refresh_from_db()
    assert job.created_by_id is None
    assert KnowledgeIngestionJob.objects.filter(pk=job.pk).exists()
