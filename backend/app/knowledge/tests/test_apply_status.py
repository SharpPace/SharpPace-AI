"""Task 5.06 — apply_job_status monotonic status (RED).

Written before the code exists (CLAUDE.md section 4, step 4). Importing
`knowledge.services` chains to `app_settings.celery` (not incorporated), so this
module fails to import until Appendix K (services) and Appendix L.1 (Celery app)
are incorporated. That ModuleNotFoundError is the expected red state.

Covers the K.9 `test_apply_status.py` row (section 5.3 monotonic rules): a stage
`running` marks the source processing; out-of-order `running` after the job is
terminal is ignored; `mark_failed` fails the first non-succeeded stage and skips
the rest; a document reaching `available` supersedes prior documents of the same
source; every callback bumps `last_heartbeat_at`.

Host-side run (from the repo root): scripts/run-backend-tests.ps1 knowledge/tests/test_apply_status.py
"""

import pytest
from django.utils import timezone

from knowledge import services
from knowledge.models import (
    KnowledgeBase,
    KnowledgeDocument,
    KnowledgeIngestionJob,
    KnowledgeSource,
)
from knowledge.tests.helpers import make_org

SHA_A = "a" * 64
SHA_B = "b" * 64


def _source(org):
    kb = KnowledgeBase.objects.create(organisation=org, name="KB")
    return KnowledgeSource.objects.create(
        organisation=org, knowledge_base=kb, source_type="document", name="Uploads"
    )


def _job(org, source, document=None):
    return KnowledgeIngestionJob.objects.create(organisation=org, source=source, document=document)


def _document(org, source, sha, state="pending"):
    return KnowledgeDocument.objects.create(
        organisation=org,
        source=source,
        file_name=f"{sha[:4]}.pdf",
        content_sha256=sha,
        processing_state=state,
        storage_key=f"k/{sha}",
    )


@pytest.mark.django_db
def test_running_sets_started_and_marks_source_processing():
    org = make_org()
    source = _source(org)
    job = _job(org, source)
    services.apply_job_status(job=job, extraction_status="running")
    job.refresh_from_db()
    source.refresh_from_db()
    assert job.started_at is not None
    assert job.last_heartbeat_at is not None
    assert job.extraction_status == "running"
    assert source.refresh_status == "processing"


@pytest.mark.django_db
def test_out_of_order_running_ignored_after_job_is_terminal():
    org = make_org()
    source = _source(org)
    job = _job(org, source)
    KnowledgeIngestionJob.objects.filter(pk=job.pk).update(
        extraction_status="succeeded",
        chunking_status="succeeded",
        embedding_status="succeeded",
        completed_at=timezone.now(),
    )
    job.refresh_from_db()
    services.apply_job_status(job=job, extraction_status="running")
    job.refresh_from_db()
    assert job.extraction_status == "succeeded"  # not reverted to running


@pytest.mark.django_db
def test_mark_failed_fails_first_stage_skips_the_rest_and_fails_source():
    org = make_org()
    source = _source(org)
    job = _job(org, source)
    KnowledgeIngestionJob.objects.filter(pk=job.pk).update(extraction_status="succeeded")
    job.refresh_from_db()
    services.apply_job_status(job=job, mark_failed=True, failure_reason="worker_timeout")
    job.refresh_from_db()
    source.refresh_from_db()
    assert job.extraction_status == "succeeded"  # already done, untouched
    assert job.chunking_status == "failed"  # first non-succeeded fails
    assert job.embedding_status == "skipped"  # the rest skipped
    assert job.completed_at is not None
    assert source.refresh_status == "failed"
    assert source.last_error


@pytest.mark.django_db
def test_available_document_supersedes_prior_documents_and_succeeds_source():
    org = make_org()
    source = _source(org)
    prior = _document(org, source, SHA_A, state="available")
    current = _document(org, source, SHA_B, state="embedding")
    job = _job(org, source, document=current)
    services.apply_job_status(
        job=job,
        extraction_status="succeeded",
        chunking_status="succeeded",
        embedding_status="succeeded",
        document_processing_state="available",
    )
    job.refresh_from_db()
    source.refresh_from_db()
    prior.refresh_from_db()
    current.refresh_from_db()
    assert job.completed_at is not None
    assert source.refresh_status == "succeeded"
    assert current.processing_state == "available"
    assert prior.processing_state == "superseded"


@pytest.mark.django_db
def test_heartbeat_advances_on_each_callback():
    org = make_org()
    source = _source(org)
    job = _job(org, source)
    services.apply_job_status(job=job, extraction_status="running")
    job.refresh_from_db()
    first = job.last_heartbeat_at
    services.apply_job_status(job=job, chunking_status="running")
    job.refresh_from_db()
    assert job.last_heartbeat_at >= first
