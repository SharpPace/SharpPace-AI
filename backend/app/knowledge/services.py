"""Knowledge services (Task 5.06, 7.02, 7.09). Functional, @transaction.atomic, audited.

Business rules: quotas, cooldown, dedup, the transactional outbox for dispatch,
monotonic status application, website page storage (7.02), and reliable purge.
Views stay thin.
"""

from __future__ import annotations

import hashlib

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.db import transaction
from django.db.models import Max, Q
from django.utils import timezone

from core.audit import record_domain_event
from core.exceptions import DomainConflictError, DomainValidationError
from knowledge.dispatch import get_dispatcher
from knowledge.models import (
    KnowledgeBase,
    KnowledgeDocument,
    KnowledgeIngestionJob,
    KnowledgeSource,
)
from knowledge.tasks import enqueue_purge

CHUNKER_VERSION = "v1"
PAGE_MAX_BYTES = 512 * 1024
_ACTIVE_DOC = ~Q(processing_state__in=["superseded", "failed", "deleted"])
_IN_FLIGHT = [KnowledgeSource.RefreshStatus.QUEUED, KnowledgeSource.RefreshStatus.PROCESSING]
_PAGE_INACTIVE = [
    KnowledgeDocument.ProcessingState.SUPERSEDED,
    KnowledgeDocument.ProcessingState.DELETED,
]


def _audit(organisation_id, event_type, entity_type, entity_ref, actor, membership, payload):
    record_domain_event(
        event_type=event_type,
        entity_type=entity_type,
        entity_ref=str(entity_ref),
        organisation_id=organisation_id,
        actor_user_id=getattr(actor, "pk", None),
        actor_membership_id=getattr(membership, "pk", None),
        redacted_payload=payload,
    )


def _dispatch_and_mark(job_pk, message):
    """on_commit hook: send the message, then stamp dispatched_at so the outbox
    sweeper (dispatched_at IS NULL) does not re-send it. If dispatch raises, the
    stamp is never written and the sweeper retries — the outbox is the backstop."""
    get_dispatcher().dispatch(message)
    KnowledgeIngestionJob.objects.filter(pk=job_pk, dispatched_at__isnull=True).update(
        dispatched_at=timezone.now()
    )


@transaction.atomic
def create_knowledge_base(*, organisation, actor=None, actor_membership=None, name, description=""):
    active = KnowledgeBase.objects.filter(
        organisation=organisation, status=KnowledgeBase.Status.ACTIVE
    )
    if active.filter(name__iexact=name).exists():
        raise DomainConflictError("A knowledge base with that name already exists.")
    if active.count() >= settings.KNOWLEDGE_MAX_KBS_PER_ORG:
        raise DomainValidationError("Knowledge base limit reached for this organisation.")
    kb = KnowledgeBase.objects.create(
        organisation=organisation,
        name=name,
        description=description,
        created_by=actor,
    )
    _audit(
        organisation.id,
        "knowledge.base.created",
        "knowledge_base",
        kb.public_id,
        actor,
        actor_membership,
        {"name": kb.name},
    )
    return kb


@transaction.atomic
def active_knowledge_base_refs(organisation):
    """Public ids and the embedding model key of the organisation's active knowledge bases.

    Used to build the Django-authorised execution context for the AI runtime. Only
    this organisation's bases are returned; the model key is the first base's (empty
    when there is none).
    """
    bases = list(
        KnowledgeBase.objects.filter(
            organisation=organisation, status=KnowledgeBase.Status.ACTIVE
        ).order_by("created_at")
    )
    return [str(kb.public_id) for kb in bases], (bases[0].embedding_model_key if bases else "")


def archive_knowledge_base(*, knowledge_base, actor=None, actor_membership=None):
    locked = KnowledgeBase.objects.select_for_update().get(pk=knowledge_base.pk)
    if locked.status == KnowledgeBase.Status.ARCHIVED:
        raise DomainConflictError("Knowledge base is already archived.")
    locked.status = KnowledgeBase.Status.ARCHIVED
    locked.save(update_fields=["status", "updated_at"])
    for source in KnowledgeSource.objects.filter(
        organisation_id=locked.organisation_id,
        knowledge_base=locked,
        status=KnowledgeSource.Status.ACTIVE,
    ):
        _archive_source(source, actor, actor_membership)
    _audit(
        locked.organisation_id,
        "knowledge.base.archived",
        "knowledge_base",
        locked.public_id,
        actor,
        actor_membership,
        {},
    )
    return locked


@transaction.atomic
def add_source(
    *,
    knowledge_base,
    actor=None,
    actor_membership=None,
    source_type,
    name,
    original_location="",
    config=None,
    content="",
):
    if knowledge_base.status != KnowledgeBase.Status.ACTIVE:
        raise DomainValidationError("Cannot add a source to an archived knowledge base.")
    if (
        KnowledgeSource.objects.filter(
            organisation_id=knowledge_base.organisation_id,
            knowledge_base=knowledge_base,
            status=KnowledgeSource.Status.ACTIVE,
        ).count()
        >= settings.KNOWLEDGE_MAX_SOURCES_PER_KB
    ):
        raise DomainValidationError("Source limit reached for this knowledge base.")
    source = KnowledgeSource.objects.create(
        organisation_id=knowledge_base.organisation_id,
        knowledge_base=knowledge_base,
        source_type=source_type,
        name=name,
        display_title=name,
        original_location=original_location,
        config=config or {},
        created_by=actor,
    )
    if source_type == KnowledgeSource.SourceType.MANUAL:
        _store_manual_document(source, content, actor)
    _audit(
        source.organisation_id,
        "knowledge.source.added",
        "knowledge_source",
        source.public_id,
        actor,
        actor_membership,
        {"source_type": source_type},
    )
    return source


def _store_manual_document(source, content, actor):
    data = content.encode("utf-8")
    digest = hashlib.sha256(data).hexdigest()
    _guard_duplicate(source.organisation_id, source.id, digest)
    key = f"knowledge/{source.organisation_id}/{source.public_id}/manual.txt"
    default_storage.save(key, ContentFile(data))
    return KnowledgeDocument.objects.create(
        organisation_id=source.organisation_id,
        source=source,
        file_name=f"{source.name}.txt",
        mime_type="text/plain",
        file_size=len(data),
        content_sha256=digest,
        storage_key=key,
        uploaded_by=actor,
    )


@transaction.atomic
def upload_document(*, knowledge_base, actor=None, actor_membership=None, uploaded_file, name=""):
    if knowledge_base.status != KnowledgeBase.Status.ACTIVE:
        raise DomainValidationError("Cannot upload to an archived knowledge base.")
    size = uploaded_file.size
    if size == 0:
        raise DomainValidationError("File is empty.")
    if size > settings.KNOWLEDGE_MAX_UPLOAD_BYTES:
        raise DomainValidationError("File exceeds the maximum upload size.")
    if (
        KnowledgeSource.objects.filter(
            organisation_id=knowledge_base.organisation_id,
            knowledge_base=knowledge_base,
            source_type=KnowledgeSource.SourceType.DOCUMENT,
            status=KnowledgeSource.Status.ACTIVE,
        ).count()
        >= settings.KNOWLEDGE_MAX_DOCS_PER_KB
    ):
        raise DomainValidationError("Document limit reached for this knowledge base.")
    data = uploaded_file.read()
    sniffed = _sniff_mime(data)
    if sniffed not in settings.KNOWLEDGE_ALLOWED_UPLOAD_TYPES:
        raise DomainValidationError(f"Unsupported file type: {sniffed or 'unknown'}.")
    digest = hashlib.sha256(data).hexdigest()
    display_name = name or getattr(uploaded_file, "name", "document")
    source = KnowledgeSource.objects.create(
        organisation_id=knowledge_base.organisation_id,
        knowledge_base=knowledge_base,
        source_type=KnowledgeSource.SourceType.DOCUMENT,
        name=display_name,
        display_title=display_name,
        original_location=getattr(uploaded_file, "name", ""),
        created_by=actor,
    )
    _guard_duplicate(source.organisation_id, source.id, digest)
    key = f"knowledge/{source.organisation_id}/{source.public_id}/{display_name}"
    stored_key = default_storage.save(key, ContentFile(data))
    document = KnowledgeDocument.objects.create(
        organisation_id=source.organisation_id,
        source=source,
        file_name=display_name,
        mime_type=sniffed,
        file_size=size,
        content_sha256=digest,
        storage_key=stored_key,
        uploaded_by=actor,
    )
    _audit(
        source.organisation_id,
        "knowledge.document.uploaded",
        "knowledge_document",
        document.public_id,
        actor,
        actor_membership,
        {"file_name": display_name, "size": size},
    )
    return source, document


def _sniff_mime(data: bytes) -> str:
    if data[:5] == b"%PDF-":
        return "application/pdf"
    if data[:2] == b"PK":
        return "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return ""
    return "text/plain"


def _guard_duplicate(organisation_id, source_id, digest):
    if (
        KnowledgeDocument.objects.filter(
            organisation_id=organisation_id,
            source_id=source_id,
            content_sha256=digest,
        )
        .filter(_ACTIVE_DOC)
        .exists()
    ):
        raise DomainConflictError("This content has already been added to the source.")


@transaction.atomic
def refresh_source(*, source, actor=None, actor_membership=None):
    if source.status != KnowledgeSource.Status.ACTIVE:
        raise DomainValidationError("Cannot refresh an archived source.")
    locked = KnowledgeSource.objects.select_for_update().get(pk=source.pk)
    if (
        locked.source_type == KnowledgeSource.SourceType.WEBSITE
        and locked.domain_verified_at is None
    ):
        raise DomainValidationError("Verify the domain before refreshing this website source.")
    if locked.refresh_status in _IN_FLIGHT:
        raise DomainConflictError("A refresh is already in progress for this source.")
    latest = (
        KnowledgeIngestionJob.objects.filter(organisation_id=locked.organisation_id, source=locked)
        .order_by("-created_at")
        .first()
    )
    if latest and latest.created_at > timezone.now() - timezone.timedelta(
        seconds=settings.KNOWLEDGE_REFRESH_COOLDOWN_SECONDS
    ):
        raise DomainConflictError("This source was refreshed too recently; try again shortly.")
    in_flight = (
        KnowledgeIngestionJob.objects.filter(
            organisation_id=locked.organisation_id,
            completed_at__isnull=True,
        )
        .exclude(source__refresh_status=KnowledgeSource.RefreshStatus.FAILED)
        .count()
    )
    if in_flight >= settings.KNOWLEDGE_MAX_CONCURRENT_INGESTIONS_PER_ORG:
        raise DomainConflictError("Too many ingestions in progress; try again shortly.")

    # A website source has no single document: its pages attach to each crawl job.
    document = None
    if locked.source_type != KnowledgeSource.SourceType.WEBSITE:
        document = (
            KnowledgeDocument.objects.filter(organisation_id=locked.organisation_id, source=locked)
            .filter(_ACTIVE_DOC)
            .order_by("-created_at")
            .first()
        )
    version = (
        KnowledgeIngestionJob.objects.filter(
            organisation_id=locked.organisation_id, source=locked
        ).aggregate(m=Max("processing_version"))["m"]
        or 0
    ) + 1
    idem = ":".join(
        [
            str(document.public_id if document else locked.public_id),
            CHUNKER_VERSION,
            locked.knowledge_base.embedding_model_key,
            str(version),
        ]
    )
    job = KnowledgeIngestionJob.objects.create(
        organisation_id=locked.organisation_id,
        source=locked,
        document=document,
        processing_version=version,
        idempotency_key=idem,
        created_by=actor,
    )
    locked.refresh_status = KnowledgeSource.RefreshStatus.QUEUED
    locked.save(update_fields=["refresh_status", "updated_at"])

    message = {
        "schema_version": 1,
        "job_id": str(job.public_id),
        "organisation_id": str(locked.organisation.public_id),
        "knowledge_base_id": str(locked.knowledge_base.public_id),
        "source_id": str(locked.public_id),
        "document_id": str(document.public_id) if document else None,
        "source_type": locked.source_type,
        "processing_version": version,
        "embedding_model_key": locked.knowledge_base.embedding_model_key,
        "correlation_id": str(job.public_id),
    }
    transaction.on_commit(lambda: _dispatch_and_mark(job.pk, message))
    _audit(
        locked.organisation_id,
        "knowledge.source.refresh_requested",
        "knowledge_source",
        locked.public_id,
        actor,
        actor_membership,
        {"job": str(job.public_id)},
    )
    return job


@transaction.atomic
def add_page(*, job, source_url, content_sha256, text, fetched_at):
    """Store one crawled page under a website job (Option A, 7.02).

    Returns (page, created, duplicate). Idempotent per (job, source_url): a retry
    with the same hash returns the stored page. Identical text under another URL
    of the same job is not stored twice and is reported as a duplicate.
    """
    locked = (
        KnowledgeIngestionJob.objects.select_for_update().select_related("source").get(pk=job.pk)
    )
    if locked.document_id is not None or (
        locked.source.source_type != KnowledgeSource.SourceType.WEBSITE
    ):
        raise DomainConflictError("Pages can only be stored for a website ingestion job.")
    if locked.completed_at is not None:
        raise DomainConflictError("This ingestion job has already completed.")
    data = text.encode("utf-8")
    if len(data) > PAGE_MAX_BYTES:
        raise DomainValidationError("Page text exceeds the maximum size.")
    if hashlib.sha256(data).hexdigest() != content_sha256:
        raise DomainValidationError("Page content does not match its hash.")

    pages = KnowledgeDocument.objects.filter(crawl_job=locked)
    existing = pages.filter(source_url=source_url).first()
    if existing is not None:
        if existing.content_sha256 != content_sha256:
            raise DomainConflictError("This page was already stored with different content.")
        return existing, False, False
    same_text = pages.filter(content_sha256=content_sha256).first()
    if same_text is not None:
        return same_text, False, True

    key = (
        f"knowledge/{locked.organisation_id}/{locked.source.public_id}"
        f"/pages/{locked.public_id}/{content_sha256}.txt"
    )
    stored_key = default_storage.save(key, ContentFile(data))
    page = KnowledgeDocument.objects.create(
        organisation_id=locked.organisation_id,
        source_id=locked.source_id,
        file_name=source_url[:255],
        mime_type="text/plain",
        file_size=len(data),
        content_sha256=content_sha256,
        storage_key=stored_key,
        source_url=source_url,
        fetched_at=fetched_at,
        crawl_job=locked,
    )
    return page, True, False


@transaction.atomic
def remove_source(*, source, actor=None, actor_membership=None):
    locked = KnowledgeSource.objects.select_for_update().get(pk=source.pk)
    if locked.status == KnowledgeSource.Status.ARCHIVED:
        raise DomainConflictError("Source is already archived.")
    _archive_source(locked, actor, actor_membership)
    return locked


@transaction.atomic
def delete_document(*, document, actor=None, actor_membership=None):
    """Mark one document deleted and purge its chunks in the AI store (7.09)."""
    locked = KnowledgeDocument.objects.select_for_update().get(pk=document.pk)
    if locked.processing_state == KnowledgeDocument.ProcessingState.DELETED:
        raise DomainConflictError("Document is already deleted.")
    locked.processing_state = KnowledgeDocument.ProcessingState.DELETED
    locked.save(update_fields=["processing_state", "updated_at"])
    organisation_public_id = str(locked.organisation.public_id)
    document_public_id = str(locked.public_id)
    transaction.on_commit(
        lambda: enqueue_purge(organisation_public_id, "document", document_public_id)
    )
    _audit(
        locked.organisation_id,
        "knowledge.document.deleted",
        "knowledge_document",
        locked.public_id,
        actor,
        actor_membership,
        {},
    )
    return locked


@transaction.atomic
def purge_organisation(*, organisation, actor=None, actor_membership=None):
    """Archive every active knowledge base and source, then purge the organisation's
    vector store in one message (7.09). One message covers all of its sources."""
    for knowledge_base in KnowledgeBase.objects.select_for_update().filter(
        organisation=organisation,
        status=KnowledgeBase.Status.ACTIVE,
    ):
        knowledge_base.status = KnowledgeBase.Status.ARCHIVED
        knowledge_base.save(update_fields=["status", "updated_at"])
    KnowledgeSource.objects.filter(
        organisation=organisation,
        status=KnowledgeSource.Status.ACTIVE,
    ).update(status=KnowledgeSource.Status.ARCHIVED, updated_at=timezone.now())
    organisation_public_id = str(organisation.public_id)
    transaction.on_commit(lambda: enqueue_purge(organisation_public_id, "organisation"))
    _audit(
        organisation.id,
        "knowledge.organisation.purged",
        "organisation",
        organisation.public_id,
        actor,
        actor_membership,
        {},
    )


def _archive_source(source, actor, membership):
    source.status = KnowledgeSource.Status.ARCHIVED
    source.save(update_fields=["status", "updated_at"])
    organisation_public_id = str(source.organisation.public_id)
    source_public_id = str(source.public_id)
    transaction.on_commit(lambda: enqueue_purge(organisation_public_id, "source", source_public_id))
    _audit(
        source.organisation_id,
        "knowledge.source.archived",
        "knowledge_source",
        source.public_id,
        actor,
        membership,
        {},
    )


def _page_target_state(*, failed, done, document_processing_state):
    """State for this job's pages, or None to leave them unchanged."""
    if failed:
        return KnowledgeDocument.ProcessingState.FAILED
    if document_processing_state:
        return KnowledgeDocument.ProcessingState(document_processing_state)
    if done:
        return KnowledgeDocument.ProcessingState.AVAILABLE
    return None


def _set_job_pages_state(job, state):
    """Move this job's live pages to state. On AVAILABLE, supersede the source's older
    live pages from other jobs, so only one crawl generation is served."""
    now = timezone.now()
    KnowledgeDocument.objects.filter(crawl_job=job).exclude(
        processing_state__in=_PAGE_INACTIVE
    ).update(processing_state=state, updated_at=now)
    if state == KnowledgeDocument.ProcessingState.AVAILABLE:
        KnowledgeDocument.objects.filter(
            organisation_id=job.organisation_id,
            source_id=job.source_id,
            crawl_job__isnull=False,
        ).filter(_ACTIVE_DOC).exclude(crawl_job=job).update(
            processing_state=KnowledgeDocument.ProcessingState.SUPERSEDED,
            updated_at=now,
        )


@transaction.atomic
def apply_job_status(
    *,
    job,
    mark_failed=False,
    failure_reason="",
    document_processing_state=None,
    pages_processed=None,
    pages_failed=None,
    chunk_count=None,
    **stage_updates,
):
    """Monotonic status application (reviewed §5.3). Called by the signed callback."""
    locked = KnowledgeIngestionJob.objects.select_for_update().get(pk=job.pk)
    fields: set[str] = set()
    if locked.started_at is None:
        locked.started_at = timezone.now()
        fields.add("started_at")
    locked.last_heartbeat_at = timezone.now()
    fields.add("last_heartbeat_at")
    if pages_processed is not None:
        locked.pages_processed = pages_processed
        fields.add("pages_processed")
    if pages_failed is not None:
        locked.pages_failed = pages_failed
        fields.add("pages_failed")
    if chunk_count is not None:
        locked.chunk_count = chunk_count
        fields.add("chunk_count")

    stages = ["extraction_status", "chunking_status", "embedding_status"]
    if mark_failed:
        # Fail the first non-succeeded stage, skip the rest.
        marked = False
        for name in stages:
            value = getattr(locked, name)
            if not marked and value != KnowledgeIngestionJob.StageStatus.SUCCEEDED:
                setattr(locked, name, KnowledgeIngestionJob.StageStatus.FAILED)
                marked = True
            elif marked and value != KnowledgeIngestionJob.StageStatus.SUCCEEDED:
                setattr(locked, name, KnowledgeIngestionJob.StageStatus.SKIPPED)
            fields.add(name)
        locked.failure_reason = (failure_reason or "failed")[:2000]
        fields.add("failure_reason")
    else:
        for name in stages:
            new = stage_updates.get(name)
            if new is None:
                continue
            # Ignore out-of-order 'running' once the job is terminal.
            if locked.completed_at is not None:
                continue
            setattr(locked, name, new)
            fields.add(name)

    terminal = {
        KnowledgeIngestionJob.StageStatus.SUCCEEDED,
        KnowledgeIngestionJob.StageStatus.FAILED,
        KnowledgeIngestionJob.StageStatus.SKIPPED,
    }
    failed = KnowledgeIngestionJob.StageStatus.FAILED in {
        locked.extraction_status,
        locked.chunking_status,
        locked.embedding_status,
    }
    done = all(getattr(locked, s) in terminal for s in stages)
    if done and locked.completed_at is None:
        locked.completed_at = timezone.now()
        fields.add("completed_at")
    locked.save(update_fields=[*fields, "updated_at"])

    source = KnowledgeSource.objects.select_for_update().get(pk=locked.source_id)
    if failed:
        source.refresh_status = KnowledgeSource.RefreshStatus.FAILED
        source.last_error = (failure_reason or "Ingestion failed.")[:2000]
    elif done:
        source.refresh_status = KnowledgeSource.RefreshStatus.SUCCEEDED
        source.last_successful_processing_at = timezone.now()
        source.last_error = ""
    else:
        source.refresh_status = KnowledgeSource.RefreshStatus.PROCESSING
    source.save(
        update_fields=[
            "refresh_status",
            "last_error",
            "last_successful_processing_at",
            "updated_at",
        ]
    )

    if source.source_type == KnowledgeSource.SourceType.WEBSITE:
        target = _page_target_state(
            failed=failed,
            done=done,
            document_processing_state=document_processing_state,
        )
        if target is not None:
            _set_job_pages_state(locked, target)
    elif locked.document_id is not None and (document_processing_state or failed):
        doc = KnowledgeDocument.objects.select_for_update().get(pk=locked.document_id)
        doc.processing_state = (
            KnowledgeDocument.ProcessingState.FAILED if failed else document_processing_state
        )
        doc.save(update_fields=["processing_state", "updated_at"])
        if not failed and doc.processing_state == KnowledgeDocument.ProcessingState.AVAILABLE:
            KnowledgeDocument.objects.filter(
                organisation_id=doc.organisation_id,
                source_id=doc.source_id,
            ).filter(_ACTIVE_DOC).exclude(pk=doc.pk).update(
                processing_state=KnowledgeDocument.ProcessingState.SUPERSEDED,
                updated_at=timezone.now(),
            )
    return locked
