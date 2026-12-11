"""Celery beat tasks and purge enqueue (reviewed §5.3, §6.5; Task 7.09).

Django's Celery app runs the sweepers on the beat schedule. Purge work is done by
the AI worker: Django enqueues `knowledge.purge` with one scope per message (the
message carries ids and the scope only, never content or internal integer keys).
"""

from __future__ import annotations

from django.utils import timezone

from app_settings.celery import celery_app
from knowledge.dispatch import INGEST_QUEUE

PURGE_TASK = "knowledge.purge"
PURGE_SCOPES = ("source", "document", "organisation")


def enqueue_purge(organisation_public_id: str, scope: str, target_id: str | None = None) -> None:
    """Send one purge message. `organisation_public_id` must be the public UUID."""
    if scope not in PURGE_SCOPES:
        raise ValueError(f"unknown purge scope: {scope}")
    celery_app.send_task(
        PURGE_TASK,
        kwargs={
            "schema_version": 1,
            "organisation_id": organisation_public_id,
            "scope": scope,
            "target_id": target_id,
        },
        queue=INGEST_QUEUE,
    )


@celery_app.task(name="knowledge.django.outbox_sweep")
def outbox_sweep() -> int:
    """Re-dispatch jobs whose on_commit dispatch was lost (dispatched_at IS NULL)."""
    from knowledge.dispatch import get_dispatcher  # noqa: PLC0415
    from knowledge.models import KnowledgeIngestionJob  # noqa: PLC0415

    dispatcher = get_dispatcher()
    # Grace window: the happy-path on_commit dispatch stamps dispatched_at within
    # seconds, so only treat a job as lost once it is older than the window.
    cutoff = timezone.now() - timezone.timedelta(seconds=90)
    pending = KnowledgeIngestionJob.objects.filter(
        dispatched_at__isnull=True,
        completed_at__isnull=True,
        created_at__lt=cutoff,
    ).select_related("source", "source__knowledge_base")[:100]
    count = 0
    for job in pending:
        source = job.source
        dispatcher.dispatch(
            {
                "schema_version": 1,
                "job_id": str(job.public_id),
                "organisation_id": str(source.knowledge_base.organisation.public_id),
                "knowledge_base_id": str(source.knowledge_base.public_id),
                "source_id": str(source.public_id),
                "document_id": str(job.document.public_id) if job.document_id else None,
                "source_type": source.source_type,
                "processing_version": job.processing_version,
                "embedding_model_key": source.knowledge_base.embedding_model_key,
                "correlation_id": str(job.public_id),
            }
        )
        job.dispatched_at = timezone.now()
        job.save(update_fields=["dispatched_at", "updated_at"])
        count += 1
    return count


@celery_app.task(name="knowledge.django.stale_job_sweep")
def stale_job_sweep() -> int:
    """Fail jobs whose heartbeat is older than the timeout, and reset the source."""
    from django.conf import settings  # noqa: PLC0415

    from knowledge.models import KnowledgeIngestionJob, KnowledgeSource  # noqa: PLC0415

    cutoff = timezone.now() - timezone.timedelta(
        seconds=settings.KNOWLEDGE_STALE_JOB_TIMEOUT_SECONDS
    )
    stale = KnowledgeIngestionJob.objects.filter(
        completed_at__isnull=True,
    ).filter(models_q_stale(cutoff))
    count = 0
    for job in stale:
        job.failure_reason = "worker_timeout"
        job.completed_at = timezone.now()
        for name in ["extraction_status", "chunking_status", "embedding_status"]:
            if getattr(job, name) != KnowledgeIngestionJob.StageStatus.SUCCEEDED:
                setattr(job, name, KnowledgeIngestionJob.StageStatus.FAILED)
        job.save()
        KnowledgeSource.objects.filter(pk=job.source_id).update(
            refresh_status=KnowledgeSource.RefreshStatus.FAILED,
            last_error="Ingestion timed out.",
            updated_at=timezone.now(),
        )
        count += 1
    return count


def models_q_stale(cutoff):
    from django.db.models import Q  # noqa: PLC0415

    return Q(last_heartbeat_at__lt=cutoff) | (
        Q(last_heartbeat_at__isnull=True) & Q(created_at__lt=cutoff)
    )


@celery_app.task(name="knowledge.django.file_expiry_sweep")
def delete_expired_files() -> int:
    """Delete stored files for documents deleted longer ago than the grace period.

    The row is kept as an audit trail, with `storage_key` cleared so the file is
    never looked up again. Returns the number of files removed.
    """
    from django.conf import settings  # noqa: PLC0415
    from django.core.files.storage import default_storage  # noqa: PLC0415

    from knowledge.models import KnowledgeDocument  # noqa: PLC0415

    cutoff = timezone.now() - timezone.timedelta(hours=settings.KNOWLEDGE_FILE_GRACE_HOURS)
    expired = KnowledgeDocument.objects.filter(
        processing_state=KnowledgeDocument.ProcessingState.DELETED,
        updated_at__lt=cutoff,
    ).exclude(storage_key="")
    count = 0
    for document in expired:
        default_storage.delete(document.storage_key)
        KnowledgeDocument.objects.filter(pk=document.pk).update(
            storage_key="",
            updated_at=timezone.now(),
        )
        count += 1
    return count
