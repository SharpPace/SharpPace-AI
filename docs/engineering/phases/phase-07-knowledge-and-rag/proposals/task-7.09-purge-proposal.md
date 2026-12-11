# Task 7.09 — Purge implementation (Django outbox, document/org purge, AI purge consumer and reconciler) — Proposal

Status: **APPROVED by project owner (2026-12-10). Owner to incorporate code.** Decisions in §7 are recorded as the recommended defaults, because the owner's approval covered the whole proposal: 2 budget `DELETE` grant approved as a boundary change; 3 empty active set proceeds with alert (Option A); 4 one scope per message; 5 archived-source file expiry deferred to a later task (documents only in this change); 6 threshold stays a constant (`100`). No file under `backend/` or `ai/src/` is changed by the assistant. The tests are already written: `backend/app/knowledge/tests/test_purge.py`, `backend/app/knowledge/tests/test_tasks.py` (3 new outbox cases), and `ai/tests/unit/test_purge_consumer.py`.

Scope: the purge gaps found while writing the 7.09 tests, plus one defect (§1.2). The HTTP route for deleting a document and the reconciler's beat schedule are out of scope; see §6.

---

## 1. Findings that drive this proposal

### 1.1 Current behaviour (verified by the test run)
- Removing or archiving a source enqueues `knowledge.purge` on commit (correct, and covered by 4 passing tests).
- **Nothing in the AI service consumes `knowledge.purge`.** `ai/src` has no purge task, so archived chunks are never deleted from the vector store.
- No document purge, no organisation purge, no deletion of stored files after `KNOWLEDGE_FILE_GRACE_HOURS` (the setting exists, nothing reads it), and no reconciler.

### 1.2 Defect (in Phase 5 code, to be fixed in this proposal)
`services.py:247` calls `enqueue_source_purge(str(source.organisation_id), …)`. `source.organisation_id` is the **internal integer foreign key** (for example `682`), not the public UUID. The test `test_purge_message_names_only_the_requesting_organisation` fails with `assert '682' == '<uuid>'`. The AI service validates the organisation as a UUID, so every real purge would be rejected as terminal. Fix: pass `source.organisation.public_id`.

### 1.3 Race found in the reconciler design
The reconciler could delete chunks for a new processing version while it is still being ingested. Django marks a version "current" only after it succeeds, so an active set keyed on `(source, current_version)` would treat in-flight chunks as orphans. This proposal keys the reconciler on **source**, not version. Older versions are already removed by `replace_source_chunks`.

---

## 2. Source check (CLAUDE.md §8a)

| Source | What it says | Outcome |
|---|---|---|
| Amos DRF `amos-drf-celery-tasks.md` (via `amos-remote`) | Tasks are thin; accept a list of ids for batch work; companion `retry_failed_*` task; `bind=True` with retries for external calls. | **Partly adopted.** Thin tasks and `bind=True` retries are adopted. The purge message is **one scope per message**, not a list of ids, so that each purge retries and fails independently (a source purge must not wait on an unrelated organisation's purge). Recorded as a deviation for owner decision (§7, decision 4). |
| Amos DRF `amos-drf-test-matrix.md` | Cross-tenant 404s, service failure paths, and task retry cases. | Used for the test set already written (see §8). |
| Context7 `/celery/celery` | `task_routes` accepts glob keys such as `knowledge.*`, matched by pattern. | Adopted. The worker's existing `knowledge.*` route already sends `knowledge.purge` to the ingest queue. The registration test was changed to match patterns the same way Celery does. |
| Context7 `/sqlalchemy/sqlalchemy` | `ColumnOperators.not_in`, and `~col.in_(...)`. | Adopted. The reconciler uses `KnowledgeChunk.source_id.not_in(...)`. |
| Project `CLAUDE.md` §5a (reuse) | One enqueue path, no duplicated logic. | Adopted. `enqueue_source_purge` is replaced by one `enqueue_purge(organisation, scope, target)`. |
| Project `CLAUDE.md` §6 (security) | Tenant id from the server, not the message; no secrets in audit or logs; purge must not cross organisations. | Adopted. Every purge is scoped to one organisation, and every query carries the organisation predicate plus RLS. |
| Project `CLAUDE.md` §4 step 10 (migrations) | Migrations are proposed in Markdown and waited on. | **No migration is needed.** No schema change: `KnowledgeDocument` already has `storage_key` and `processing_state`. |

No Amos or Context7 suggestion changes an approved decision. No new dependency is added.

---

## 3. Behaviour

### 3.1 Django
- `enqueue_purge(organisation_public_id, scope, target_id=None)` sends `knowledge.purge` with **kwargs**: `schema_version`, `organisation_id`, `scope`, `target_id`. Scope is one of `source`, `document`, `organisation`. The message is sent on the ingest queue, after commit.
- Source archive (`_archive_source`) sends `scope="source"` with the **public** organisation id (defect fix §1.2).
- `delete_document(document=…)`: marks the document `deleted`, audits it, and sends `scope="document"` on commit. Refuses a document that is already deleted.
- `purge_organisation(organisation=…)`: archives every active knowledge base and source, and sends one `scope="organisation"` message on commit.
- `delete_expired_files()` (beat-ready task): removes stored files for documents in state `deleted` whose `updated_at` is older than `KNOWLEDGE_FILE_GRACE_HOURS`, then clears `storage_key` so the row stays as an audit trail.

### 3.2 AI service
- `run_purge(message)` validates the message (schema version 1, known scope, UUID organisation, UUID target for `source` and `document`). An invalid message raises `TerminalIngestionError` and deletes nothing.
- `source` → `delete_source_chunks`; `document` → `delete_document_chunks`; `organisation` → `delete_org_chunks` **and** `delete_org_budget_rows` (proposal F.4: the purge must also remove budget rows). All run in one transaction with `app.org_id` set.
- The Celery task `knowledge.purge` (worker.py) retries **transient** failures with the existing jittered backoff, up to `MAX_RETRIES`, then logs `transient_exhausted`. A terminal refusal is logged with its error code only.
- `reconcile_organisation(organisation_id)`: fetches the organisation's active source ids from Django (signed `GET …/active-sources/`), deletes every chunk and embedding row whose source is not in that set, and logs a warning when more than `RECONCILE_ALERT_THRESHOLD` rows are removed in one run.

### 3.3 Message contract (shared)
```
{ "schema_version": 1, "organisation_id": "<uuid>", "scope": "source|document|organisation",
  "target_id": "<uuid>" | null }
```
No content, no secrets, no internal integer ids.

---

## 4. Security impact
- **Tenant isolation:** purge runs inside `app.org_id`, so RLS applies. Every delete is also filtered by the organisation predicate (RR-A, layers 1 and 2).
- **Input validation:** the AI service rejects a non-UUID organisation or target, and an unknown scope, before any query.
- **Fail closed:** an unknown scope deletes nothing. A reconciler run with an unreachable Django deletes nothing (the signed fetch raises a transient error, and the run stops before any delete).
- **Logs:** only scope, organisation id, counts and error codes are logged. No content.
- **Database role:** the purge needs `DELETE` on the budget tables. This is a change to a security boundary (proposal F.4), so it needs owner approval, and it is decision 2 in §7.

---

## 5. Database and migrations
**None.** No schema change. The purge only deletes rows and clears `storage_key`.

Operational note: the `ai_app` role needs `DELETE` on `embedding_token_day` and `embedding_token_reservation` for the organisation purge to succeed. I have not yet checked the database setup grant script for these grants. Until that check is done and the owner approves decision 2, treat the grant as missing.

---

## 6. Out of scope
- The HTTP route to delete a document (the "DELETE documents endpoint" finding from 7.01). `services.delete_document` is the service it will call.
- The beat schedule for the reconciler. It needs an organisation enumeration (the reconciler is per organisation), which is a separate design.
- File expiry for **archived source** documents. The rule in §3.1 covers documents in state `deleted`, which is what `delete_document` sets. Whether archiving a source should also expire its files is decision 5 in §7.

---

## 7. Owner decisions needed
1. **Approve** this proposal, or request changes.
2. **Budget-table `DELETE` grant** for the AI application role (proposal F.4 open decision). Required for the organisation purge to remove budget rows.
3. **Empty active set.** If an organisation has no active sources, the reconciler deletes all of its chunks. This is correct when the organisation really has no sources, but a bug that returns an empty list would wipe the organisation's vector store. Option A (recommended): proceed, and rely on the alert. Option B: refuse an empty set and require a manual purge.
4. **Message shape.** One scope per message (recommended, see §2) rather than Amos's list-of-ids rule.
5. **Archived-source file expiry.** Expire stored files when a source is archived (not only when a document is deleted).
6. **`RECONCILE_ALERT_THRESHOLD`.** Proposed as a module constant (`100`). Move to settings (`AI_RECONCILE_ALERT_THRESHOLD`) if you want it operator-tunable.

---

## 8. Files

Each file below is complete. Django files come first, then the AI service.

### 8.1 `backend/app/knowledge/tasks.py` — full file

```python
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
        dispatched_at__isnull=True, completed_at__isnull=True, created_at__lt=cutoff,
    ).select_related("source", "source__knowledge_base")[:100]
    count = 0
    for job in pending:
        source = job.source
        dispatcher.dispatch({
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
        })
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
            last_error="Ingestion timed out.", updated_at=timezone.now(),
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
            storage_key="", updated_at=timezone.now(),
        )
        count += 1
    return count
```

### 8.2 `backend/app/knowledge/services.py` — full file

```python
"""Knowledge services (Task 5.06, 7.09). Functional, @transaction.atomic, audited.

Business rules: quotas, cooldown, dedup, the transactional outbox for dispatch,
monotonic status application, and reliable purge. Views stay thin.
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
_ACTIVE_DOC = ~Q(processing_state__in=["superseded", "failed", "deleted"])
_IN_FLIGHT = [KnowledgeSource.RefreshStatus.QUEUED, KnowledgeSource.RefreshStatus.PROCESSING]


def _audit(organisation_id, event_type, entity_type, entity_ref, actor, membership, payload):
    record_domain_event(
        event_type=event_type, entity_type=entity_type, entity_ref=str(entity_ref),
        organisation_id=organisation_id, actor_user_id=getattr(actor, "pk", None),
        actor_membership_id=getattr(membership, "pk", None), redacted_payload=payload,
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
        organisation=organisation, name=name, description=description, created_by=actor,
    )
    _audit(organisation.id, "knowledge.base.created", "knowledge_base", kb.public_id,
           actor, actor_membership, {"name": kb.name})
    return kb


@transaction.atomic
def archive_knowledge_base(*, knowledge_base, actor=None, actor_membership=None):
    locked = KnowledgeBase.objects.select_for_update().get(pk=knowledge_base.pk)
    if locked.status == KnowledgeBase.Status.ARCHIVED:
        raise DomainConflictError("Knowledge base is already archived.")
    locked.status = KnowledgeBase.Status.ARCHIVED
    locked.save(update_fields=["status", "updated_at"])
    for source in KnowledgeSource.objects.filter(
        organisation_id=locked.organisation_id, knowledge_base=locked,
        status=KnowledgeSource.Status.ACTIVE,
    ):
        _archive_source(source, actor, actor_membership)
    _audit(locked.organisation_id, "knowledge.base.archived", "knowledge_base",
           locked.public_id, actor, actor_membership, {})
    return locked


@transaction.atomic
def add_source(*, knowledge_base, actor=None, actor_membership=None, source_type, name,
               original_location="", config=None, content=""):
    if knowledge_base.status != KnowledgeBase.Status.ACTIVE:
        raise DomainValidationError("Cannot add a source to an archived knowledge base.")
    if KnowledgeSource.objects.filter(
        organisation_id=knowledge_base.organisation_id, knowledge_base=knowledge_base,
        status=KnowledgeSource.Status.ACTIVE,
    ).count() >= settings.KNOWLEDGE_MAX_SOURCES_PER_KB:
        raise DomainValidationError("Source limit reached for this knowledge base.")
    source = KnowledgeSource.objects.create(
        organisation_id=knowledge_base.organisation_id, knowledge_base=knowledge_base,
        source_type=source_type, name=name, display_title=name,
        original_location=original_location, config=config or {}, created_by=actor,
    )
    if source_type == KnowledgeSource.SourceType.MANUAL:
        _store_manual_document(source, content, actor)
    _audit(source.organisation_id, "knowledge.source.added", "knowledge_source",
           source.public_id, actor, actor_membership, {"source_type": source_type})
    return source


def _store_manual_document(source, content, actor):
    data = content.encode("utf-8")
    digest = hashlib.sha256(data).hexdigest()
    _guard_duplicate(source.organisation_id, source.id, digest)
    key = f"knowledge/{source.organisation_id}/{source.public_id}/manual.txt"
    default_storage.save(key, ContentFile(data))
    return KnowledgeDocument.objects.create(
        organisation_id=source.organisation_id, source=source,
        file_name=f"{source.name}.txt", mime_type="text/plain", file_size=len(data),
        content_sha256=digest, storage_key=key, uploaded_by=actor,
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
    if KnowledgeSource.objects.filter(
        organisation_id=knowledge_base.organisation_id, knowledge_base=knowledge_base,
        source_type=KnowledgeSource.SourceType.DOCUMENT, status=KnowledgeSource.Status.ACTIVE,
    ).count() >= settings.KNOWLEDGE_MAX_DOCS_PER_KB:
        raise DomainValidationError("Document limit reached for this knowledge base.")
    data = uploaded_file.read()
    sniffed = _sniff_mime(data)
    if sniffed not in settings.KNOWLEDGE_ALLOWED_UPLOAD_TYPES:
        raise DomainValidationError(f"Unsupported file type: {sniffed or 'unknown'}.")
    digest = hashlib.sha256(data).hexdigest()
    display_name = name or getattr(uploaded_file, "name", "document")
    source = KnowledgeSource.objects.create(
        organisation_id=knowledge_base.organisation_id, knowledge_base=knowledge_base,
        source_type=KnowledgeSource.SourceType.DOCUMENT, name=display_name,
        display_title=display_name, original_location=getattr(uploaded_file, "name", ""),
        created_by=actor,
    )
    _guard_duplicate(source.organisation_id, source.id, digest)
    key = f"knowledge/{source.organisation_id}/{source.public_id}/{display_name}"
    stored_key = default_storage.save(key, ContentFile(data))
    document = KnowledgeDocument.objects.create(
        organisation_id=source.organisation_id, source=source, file_name=display_name,
        mime_type=sniffed, file_size=size, content_sha256=digest, storage_key=stored_key,
        uploaded_by=actor,
    )
    _audit(source.organisation_id, "knowledge.document.uploaded", "knowledge_document",
           document.public_id, actor, actor_membership, {"file_name": display_name, "size": size})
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
    if KnowledgeDocument.objects.filter(
        organisation_id=organisation_id, source_id=source_id, content_sha256=digest,
    ).filter(_ACTIVE_DOC).exists():
        raise DomainConflictError("This content has already been added to the source.")


@transaction.atomic
def refresh_source(*, source, actor=None, actor_membership=None):
    if source.status != KnowledgeSource.Status.ACTIVE:
        raise DomainValidationError("Cannot refresh an archived source.")
    locked = KnowledgeSource.objects.select_for_update().get(pk=source.pk)
    if locked.refresh_status in _IN_FLIGHT:
        raise DomainConflictError("A refresh is already in progress for this source.")
    latest = KnowledgeIngestionJob.objects.filter(
        organisation_id=locked.organisation_id, source=locked
    ).order_by("-created_at").first()
    if latest and latest.created_at > timezone.now() - timezone.timedelta(
        seconds=settings.KNOWLEDGE_REFRESH_COOLDOWN_SECONDS
    ):
        raise DomainConflictError("This source was refreshed too recently; try again shortly.")
    in_flight = KnowledgeIngestionJob.objects.filter(
        organisation_id=locked.organisation_id, completed_at__isnull=True,
    ).exclude(source__refresh_status=KnowledgeSource.RefreshStatus.FAILED).count()
    if in_flight >= settings.KNOWLEDGE_MAX_CONCURRENT_INGESTIONS_PER_ORG:
        raise DomainConflictError("Too many ingestions in progress; try again shortly.")

    document = KnowledgeDocument.objects.filter(
        organisation_id=locked.organisation_id, source=locked
    ).filter(_ACTIVE_DOC).order_by("-created_at").first()
    version = (KnowledgeIngestionJob.objects.filter(
        organisation_id=locked.organisation_id, source=locked
    ).aggregate(m=Max("processing_version"))["m"] or 0) + 1
    idem = ":".join([
        str(document.public_id if document else locked.public_id),
        CHUNKER_VERSION, locked.knowledge_base.embedding_model_key, str(version),
    ])
    job = KnowledgeIngestionJob.objects.create(
        organisation_id=locked.organisation_id, source=locked, document=document,
        processing_version=version, idempotency_key=idem, created_by=actor,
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
    _audit(locked.organisation_id, "knowledge.source.refresh_requested", "knowledge_source",
           locked.public_id, actor, actor_membership, {"job": str(job.public_id)})
    return job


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
    transaction.on_commit(lambda: enqueue_purge(
        organisation_public_id, "document", document_public_id))
    _audit(locked.organisation_id, "knowledge.document.deleted", "knowledge_document",
           locked.public_id, actor, actor_membership, {})
    return locked


@transaction.atomic
def purge_organisation(*, organisation, actor=None, actor_membership=None):
    """Archive every active knowledge base and source, then purge the organisation's
    vector store in one message (7.09). One message covers all of its sources."""
    for knowledge_base in KnowledgeBase.objects.select_for_update().filter(
        organisation=organisation, status=KnowledgeBase.Status.ACTIVE,
    ):
        knowledge_base.status = KnowledgeBase.Status.ARCHIVED
        knowledge_base.save(update_fields=["status", "updated_at"])
    KnowledgeSource.objects.filter(
        organisation=organisation, status=KnowledgeSource.Status.ACTIVE,
    ).update(status=KnowledgeSource.Status.ARCHIVED, updated_at=timezone.now())
    organisation_public_id = str(organisation.public_id)
    transaction.on_commit(lambda: enqueue_purge(organisation_public_id, "organisation"))
    _audit(organisation.id, "knowledge.organisation.purged", "organisation",
           organisation.public_id, actor, actor_membership, {})


def _archive_source(source, actor, membership):
    source.status = KnowledgeSource.Status.ARCHIVED
    source.save(update_fields=["status", "updated_at"])
    organisation_public_id = str(source.organisation.public_id)
    source_public_id = str(source.public_id)
    transaction.on_commit(lambda: enqueue_purge(
        organisation_public_id, "source", source_public_id))
    _audit(source.organisation_id, "knowledge.source.archived", "knowledge_source",
           source.public_id, actor, membership, {})


@transaction.atomic
def apply_job_status(*, job, mark_failed=False, failure_reason="",
                     document_processing_state=None, pages_processed=None,
                     chunk_count=None, **stage_updates):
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

    terminal = {KnowledgeIngestionJob.StageStatus.SUCCEEDED,
                KnowledgeIngestionJob.StageStatus.FAILED,
                KnowledgeIngestionJob.StageStatus.SKIPPED}
    failed = KnowledgeIngestionJob.StageStatus.FAILED in {
        locked.extraction_status, locked.chunking_status, locked.embedding_status}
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
    source.save(update_fields=["refresh_status", "last_error",
                               "last_successful_processing_at", "updated_at"])

    if locked.document_id is not None and (document_processing_state or failed):
        doc = KnowledgeDocument.objects.select_for_update().get(pk=locked.document_id)
        doc.processing_state = (
            KnowledgeDocument.ProcessingState.FAILED if failed
            else document_processing_state
        )
        doc.save(update_fields=["processing_state", "updated_at"])
        if not failed and doc.processing_state == KnowledgeDocument.ProcessingState.AVAILABLE:
            KnowledgeDocument.objects.filter(
                organisation_id=doc.organisation_id, source_id=doc.source_id,
            ).filter(_ACTIVE_DOC).exclude(pk=doc.pk).update(
                processing_state=KnowledgeDocument.ProcessingState.SUPERSEDED,
                updated_at=timezone.now(),
            )
    return locked
```

### 8.3 `ai/src/modules/knowledge/store/repository.py` — full file

```python
"""Tenant-scoped repository for the AI-service vector store (reviewed §6.2, RR-A).

The only query surface for knowledge_chunk and chunk_embedding. Every method:
- takes organisation_id as a required keyword argument, validated as a UUID;
- sets app.org_id for the current transaction, so PostgreSQL row-level security
  applies (set_config with is_local = true);
- filters on organisation_id explicitly, as defence in depth.

The caller owns the transaction: open it with session.begin(). Methods flush
but never commit. Methods refuse to run outside a transaction, because
set_config(..., true) would otherwise be lost at autocommit.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy import and_, delete, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.modules.knowledge.store.models import EMBED_DIM, ChunkEmbedding, KnowledgeChunk


@dataclass(frozen=True, slots=True)
class StoredChunk:
    index: int
    content: str
    token_count: int
    citation: dict[str, Any]
    content_sha256: str
    vector: Sequence[float]


@dataclass(frozen=True, slots=True)
class SearchHit:
    chunk_id: int
    source_id: str
    document_id: str | None
    content: str
    citation: dict[str, Any]
    content_sha256: str
    distance: float


def _uuid_text(value: object, field: str) -> str:
    try:
        return str(uuid.UUID(str(value)))
    except ValueError as exc:
        raise ValueError(f"{field} must be a UUID") from exc


def _validate_chunks(chunks: Sequence[StoredChunk]) -> None:
    indexes = [c.index for c in chunks]
    if len(set(indexes)) != len(indexes):
        raise ValueError("chunk indexes must be unique within one processing version")
    for c in chunks:
        if c.index < 0 or c.token_count < 0:
            raise ValueError("chunk index and token_count must be non-negative")
        if len(c.content_sha256) != 64:
            raise ValueError("content_sha256 must be a 64-character hex digest")
        if len(c.vector) != EMBED_DIM:
            raise ValueError(f"vector must have {EMBED_DIM} dimensions")


class ChunkRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    def _require_transaction(self) -> None:
        if not self._session.in_transaction():
            raise RuntimeError("ChunkRepository methods must run inside session.begin()")

    async def _scope(self, organisation_id: str) -> None:
        # is_local = true: the setting lasts only for the current transaction.
        await self._session.execute(
            text("SELECT set_config('app.org_id', :org, true)"), {"org": organisation_id}
        )

    async def _delete_chunks(self, organisation_id: str, *conditions: Any) -> int:
        result = await self._session.execute(
            delete(KnowledgeChunk).where(
                KnowledgeChunk.organisation_id == organisation_id, *conditions
            )
        )
        return result.rowcount

    async def replace_source_chunks(
        self,
        *,
        organisation_id: object,
        knowledge_base_id: object,
        source_id: object,
        document_id: object,
        processing_version: int,
        model_key: str,
        chunks: Sequence[StoredChunk],
    ) -> int:
        """Write one processing version, then remove older versions of the source.

        Idempotent on redelivery: the same version is cleared first (embeddings
        cascade), so a repeated write replaces rather than duplicates. Returns the
        number of chunks written.
        """
        org = _uuid_text(organisation_id, "organisation_id")
        kb = _uuid_text(knowledge_base_id, "knowledge_base_id")
        src = _uuid_text(source_id, "source_id")
        doc = _uuid_text(document_id, "document_id")
        if processing_version < 1:
            raise ValueError("processing_version must be at least 1")
        if not model_key:
            raise ValueError("model_key is required")
        _validate_chunks(chunks)
        self._require_transaction()
        await self._scope(org)

        await self._delete_chunks(
            org,
            KnowledgeChunk.source_id == src,
            KnowledgeChunk.processing_version == processing_version,
        )
        if not chunks:
            await self._session.flush()
            return 0

        await self._session.execute(
            insert(KnowledgeChunk),
            [
                {
                    "organisation_id": org,
                    "knowledge_base_id": kb,
                    "source_id": src,
                    "document_id": doc,
                    "processing_version": processing_version,
                    "chunk_index": c.index,
                    "chunker_version": "v1",
                    "content": c.content,
                    "content_sha256": c.content_sha256,
                    "token_count": c.token_count,
                    "citation": c.citation,
                }
                for c in chunks
            ],
        )

        # RETURNING order is not guaranteed by SQL, so map ids by chunk_index.
        rows = (
            await self._session.execute(
                select(KnowledgeChunk.id, KnowledgeChunk.chunk_index).where(
                    KnowledgeChunk.organisation_id == org,
                    KnowledgeChunk.source_id == src,
                    KnowledgeChunk.processing_version == processing_version,
                )
            )
        ).all()
        id_by_index = {row.chunk_index: row.id for row in rows}

        embedding_rows = [
            {
                "chunk_id": id_by_index[c.index],
                "organisation_id": org,
                "knowledge_base_id": kb,
                "model_key": model_key,
                "embedding": list(c.vector),
            }
            for c in chunks
        ]
        upsert = insert(ChunkEmbedding).values(embedding_rows)
        upsert = upsert.on_conflict_do_update(
            index_elements=["chunk_id", "model_key"],
            set_={
                "embedding": upsert.excluded.embedding,
                "organisation_id": upsert.excluded.organisation_id,
                "knowledge_base_id": upsert.excluded.knowledge_base_id,
            },
        )
        await self._session.execute(upsert)

        # Contract: drop older processing versions of this source only.
        await self._delete_chunks(
            org,
            KnowledgeChunk.source_id == src,
            KnowledgeChunk.processing_version < processing_version,
        )
        await self._session.flush()
        return len(chunks)

    async def find_embeddings_by_digest(
        self,
        *,
        organisation_id: object,
        model_key: str,
        digests: set[str],
    ) -> dict[str, list[float]]:
        """Return stored vectors for content hashes already embedded under model_key."""
        org = _uuid_text(organisation_id, "organisation_id")
        if not digests:
            return {}
        self._require_transaction()
        await self._scope(org)
        result = await self._session.execute(
            select(KnowledgeChunk.content_sha256, ChunkEmbedding.embedding)
            .join(ChunkEmbedding, ChunkEmbedding.chunk_id == KnowledgeChunk.id)
            .where(
                KnowledgeChunk.organisation_id == org,
                ChunkEmbedding.organisation_id == org,
                ChunkEmbedding.model_key == model_key,
                KnowledgeChunk.content_sha256.in_(sorted(digests)),
            )
        )
        return {sha: list(vector) for sha, vector in result.all()}

    async def search(
        self,
        *,
        organisation_id: object,
        query_vector: Sequence[float],
        model_key: str,
        knowledge_base_ids: Sequence[object],
        top_k: int,
        overfetch: int,
        ef_search: int = 80,
        max_scan_tuples: int = 20000,
        max_chunks_per_document: int = 2,
    ) -> list[SearchHit]:
        """Tenant-scoped similarity search (P7-OD7, P7-OD8).

        Over-fetches top_k * overfetch candidates by cosine distance, then
        applies, in order: content-hash dedup, max chunks per document, and the
        top_k cut. Labels ([S1..Sn]) are assigned by the caller after this.
        """
        org = _uuid_text(organisation_id, "organisation_id")
        kb_ids = sorted({_uuid_text(k, "knowledge_base_id") for k in knowledge_base_ids})
        if not kb_ids or top_k < 1 or overfetch < 1:
            return []
        if len(query_vector) != EMBED_DIM:
            raise ValueError(f"query_vector must have {EMBED_DIM} dimensions")
        self._require_transaction()
        await self._scope(org)

        # Session-local HNSW settings. Values are integers, validated by int().
        await self._session.execute(text(f"SET LOCAL hnsw.ef_search = {int(ef_search)}"))
        await self._session.execute(text("SET LOCAL hnsw.iterative_scan = relaxed_order"))
        await self._session.execute(
            text(f"SET LOCAL hnsw.max_scan_tuples = {int(max_scan_tuples)}")
        )

        distance = ChunkEmbedding.embedding.cosine_distance(list(query_vector))
        stmt = (
            select(KnowledgeChunk, distance.label("distance"))
            .join(
                ChunkEmbedding,
                and_(
                    ChunkEmbedding.chunk_id == KnowledgeChunk.id,
                    ChunkEmbedding.model_key == model_key,
                ),
            )
            .where(
                KnowledgeChunk.organisation_id == org,
                ChunkEmbedding.organisation_id == org,
                KnowledgeChunk.knowledge_base_id.in_(kb_ids),
                ChunkEmbedding.knowledge_base_id.in_(kb_ids),
            )
            .order_by(distance)
            .limit(top_k * overfetch)
        )
        rows = (await self._session.execute(stmt)).all()

        hits: list[SearchHit] = []
        seen_digests: set[str] = set()
        per_document: dict[str, int] = {}
        for chunk, dist in rows:
            if chunk.content_sha256 in seen_digests:
                continue
            document_key = chunk.document_id or chunk.source_id
            if per_document.get(document_key, 0) >= max_chunks_per_document:
                continue
            seen_digests.add(chunk.content_sha256)
            per_document[document_key] = per_document.get(document_key, 0) + 1
            hits.append(
                SearchHit(
                    chunk_id=chunk.id,
                    source_id=chunk.source_id,
                    document_id=chunk.document_id,
                    content=chunk.content,
                    citation=chunk.citation,
                    content_sha256=chunk.content_sha256,
                    distance=float(dist),
                )
            )
            if len(hits) == top_k:
                break
        return hits

    async def delete_source_chunks(self, *, organisation_id: object, source_id: object) -> int:
        org = _uuid_text(organisation_id, "organisation_id")
        src = _uuid_text(source_id, "source_id")
        self._require_transaction()
        await self._scope(org)
        return await self._delete_chunks(org, KnowledgeChunk.source_id == src)

    async def delete_document_chunks(
        self, *, organisation_id: object, document_id: object
    ) -> int:
        org = _uuid_text(organisation_id, "organisation_id")
        doc = _uuid_text(document_id, "document_id")
        self._require_transaction()
        await self._scope(org)
        return await self._delete_chunks(org, KnowledgeChunk.document_id == doc)

    async def delete_org_chunks(self, *, organisation_id: object) -> int:
        org = _uuid_text(organisation_id, "organisation_id")
        self._require_transaction()
        await self._scope(org)
        return await self._delete_chunks(org)

    async def delete_orphaned_chunks(
        self, *, organisation_id: object, active_source_ids: Sequence[object]
    ) -> int:
        """Delete rows whose source is not in the active set (reconciler, §6.5).

        Keyed on source, not (source, version): a version still being ingested is
        not yet current in Django and must survive. Older versions of active
        sources are removed by replace_source_chunks, so they are not handled here.
        An empty active set deletes every row for the organisation.
        """
        org = _uuid_text(organisation_id, "organisation_id")
        active = sorted({_uuid_text(s, "source_id") for s in active_source_ids})
        self._require_transaction()
        await self._scope(org)
        if not active:
            return await self._delete_chunks(org)
        return await self._delete_chunks(org, KnowledgeChunk.source_id.not_in(active))
```

### 8.4 `ai/src/modules/knowledge/ingestion/budget.py` — full file

```python
"""Daily embedding-token budget per organisation (P7-OD6 billing note).

Idempotent per job: the reservation's primary key is job_id. A transient retry
of the same job finds its reservation and returns True without charging again.

Concurrency: the daily counter row is locked with SELECT ... FOR UPDATE inside
the reservation transaction, so two jobs of one organisation cannot both pass
the limit check.

Not released on terminal failure in this version. A failed job keeps the tokens
it reserved. This is conservative and is listed as an open decision in F.4.
Purge removes an organisation's rows (delete_org_budget_rows, Task 7.09).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone

from sqlalchemy import delete, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.modules.knowledge.store.models import EmbeddingTokenDay, EmbeddingTokenReservation


def _uuid_text(value: object, field: str) -> str:
    try:
        return str(uuid.UUID(str(value)))
    except ValueError as exc:
        raise ValueError(f"{field} must be a UUID") from exc


async def reserve_embedding_tokens(
    engine: AsyncEngine,
    *,
    job_id: object,
    organisation_id: object,
    tokens: int,
    daily_limit: int,
    today: date | None = None,
) -> bool:
    """Reserve tokens for one job. Returns True if reserved (or already reserved
    for this job), False if the organisation's daily limit would be exceeded."""
    if tokens < 0:
        raise ValueError("tokens must be non-negative")
    if daily_limit < 0:
        raise ValueError("daily_limit must be non-negative")
    job = _uuid_text(job_id, "job_id")
    org = _uuid_text(organisation_id, "organisation_id")
    usage_date = today or datetime.now(timezone.utc).date()

    async with AsyncSession(engine, expire_on_commit=False) as session, session.begin():
        await session.execute(
            text("SELECT set_config('app.org_id', :org, true)"), {"org": org}
        )

        if await session.get(EmbeddingTokenReservation, job) is not None:
            return True  # idempotent redelivery: already charged

        await session.execute(
            insert(EmbeddingTokenDay)
            .values(organisation_id=org, usage_date=usage_date, tokens_reserved=0)
            .on_conflict_do_nothing(index_elements=["organisation_id", "usage_date"])
        )
        day = (
            await session.execute(
                select(EmbeddingTokenDay)
                .where(
                    EmbeddingTokenDay.organisation_id == org,
                    EmbeddingTokenDay.usage_date == usage_date,
                )
                .with_for_update()
            )
        ).scalar_one()

        if day.tokens_reserved + tokens > daily_limit:
            return False

        day.tokens_reserved += tokens
        session.add(
            EmbeddingTokenReservation(
                job_id=job,
                organisation_id=org,
                usage_date=usage_date,
                tokens=tokens,
            )
        )
        return True


async def delete_org_budget_rows(session: AsyncSession, *, organisation_id: object) -> None:
    """Purge one organisation's budget rows (proposal F.4, Task 7.09).

    Runs inside the caller's transaction, with app.org_id set so RLS applies.
    Reservations are removed before the daily counters they refer to.
    """
    org = _uuid_text(organisation_id, "organisation_id")
    await session.execute(
        text("SELECT set_config('app.org_id', :org, true)"), {"org": org}
    )
    await session.execute(
        delete(EmbeddingTokenReservation).where(
            EmbeddingTokenReservation.organisation_id == org
        )
    )
    await session.execute(
        delete(EmbeddingTokenDay).where(EmbeddingTokenDay.organisation_id == org)
    )
```

### 8.5 `ai/src/modules/knowledge/ingestion/django_client.py` — full file

```python
"""Signed client for the Django internal job endpoints (Option A, owner-confirmed).

Signing matches the Phase 6 verifier:
    canonical = f"{METHOD}.{path}.{timestamp}.{nonce}.{sha256(body)}"
    signature = HMAC-SHA256(AI_INTERNAL_TOKEN, canonical), lowercase hex
Sent as X-SharpPace-Timestamp, X-SharpPace-Nonce, X-SharpPace-Signature.
The query string is not signed, so these routes take no query parameters.

Retry policy: transport errors, timeouts, 429 and 5xx are transient and retried
with a short linear delay. Other 4xx responses are terminal and are not retried.

Task 7.09 adds `get_active_source_ids`, the signed read the nightly reconciler uses.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import secrets
import time
from typing import Any, Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field

from src.infrastructure.config import get_settings
from src.modules.knowledge.ingestion.errors import (
    TerminalIngestionError,
    TransientIngestionError,
)

# Must equal the constants in ai/src/modules/execution_context/dependencies.py
# (TIMESTAMP_HEADER, NONCE_HEADER, SIGNATURE_HEADER). Defined here rather than
# imported, so this client does not depend on the FastAPI dependency module.
TIMESTAMP_HEADER = "X-SharpPace-Timestamp"
NONCE_HEADER = "X-SharpPace-Nonce"
SIGNATURE_HEADER = "X-SharpPace-Signature"

_API_PREFIX = "/api/v1/knowledge/internal/jobs"
_ORG_API_PREFIX = "/api/v1/knowledge/internal/organisations"
_MAX_ATTEMPTS = 3
_RETRY_DELAY_SECONDS = 0.5


class ContentTooLargeError(TerminalIngestionError):
    error_code = "too_large"


class StatusUpdate(BaseModel):
    """Body of the signed status callback. Stages send running and succeeded only;
    the worker sends mark_failed. Codes and counts only, never content."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    extraction_status: Literal["running", "succeeded"] | None = None
    chunking_status: Literal["running", "succeeded"] | None = None
    embedding_status: Literal["running", "succeeded"] | None = None
    document_processing_state: (
        Literal["extracting", "chunking", "embedding", "available"] | None
    ) = None
    chunk_count: int | None = Field(default=None, ge=0)
    pages_processed: int | None = Field(default=None, ge=0)
    failure_reason: str | None = Field(default=None, max_length=64)
    mark_failed: bool = False


def sign_request(
    *, token: str, method: str, path: str, timestamp: int, nonce: str, body: bytes
) -> str:
    digest = hashlib.sha256(body).hexdigest()
    canonical = f"{method.upper()}.{path}.{timestamp}.{nonce}.{digest}".encode()
    return hmac.new(token.encode(), canonical, hashlib.sha256).hexdigest()


def _raise_for_status(response: httpx.Response) -> None:
    if response.status_code == 429 or response.status_code >= 500:
        raise TransientIngestionError("django returned a retryable status")
    if response.status_code >= 400:
        raise TerminalIngestionError("django rejected the internal request")


class DjangoInternalClient:
    def __init__(self, *, base_url: str, token: str, http: httpx.AsyncClient) -> None:
        self._base_url = base_url.rstrip("/")
        self._token = token
        self._http = http

    @classmethod
    def from_settings(cls) -> DjangoInternalClient:
        settings = get_settings()
        http = httpx.AsyncClient(
            timeout=settings.ingest_per_request_timeout_s,
            follow_redirects=False,
        )
        return cls(
            base_url=settings.core_api_base_url,
            token=settings.internal_token.get_secret_value(),
            http=http,
        )

    async def __aenter__(self) -> DjangoInternalClient:
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        await self._http.aclose()

    def _signed_headers(self, method: str, path: str, body: bytes) -> dict[str, str]:
        # A fresh timestamp and nonce for every attempt: a retry is a new request.
        timestamp = int(time.time())
        nonce = secrets.token_hex(16)
        headers = {
            TIMESTAMP_HEADER: str(timestamp),
            NONCE_HEADER: nonce,
            SIGNATURE_HEADER: sign_request(
                token=self._token,
                method=method,
                path=path,
                timestamp=timestamp,
                nonce=nonce,
                body=body,
            ),
        }
        if body:
            headers["Content-Type"] = "application/json"
        return headers

    async def _with_retries(self, operation):
        last_error: TransientIngestionError | None = None
        for attempt in range(_MAX_ATTEMPTS):
            try:
                return await operation()
            except TransientIngestionError as exc:
                last_error = exc
                await asyncio.sleep(_RETRY_DELAY_SECONDS * (attempt + 1))
        raise TransientIngestionError("django internal endpoint unavailable") from last_error

    async def _request(
        self, method: str, path: str, *, json_body: dict[str, Any] | None = None
    ) -> httpx.Response:
        body = (
            b""
            if json_body is None
            else json.dumps(json_body, separators=(",", ":"), sort_keys=True).encode()
        )

        async def attempt() -> httpx.Response:
            try:
                response = await self._http.request(
                    method,
                    self._base_url + path,
                    content=body,
                    headers=self._signed_headers(method, path, body),
                )
            except httpx.TransportError as exc:
                raise TransientIngestionError("django unreachable") from exc
            _raise_for_status(response)
            return response

        return await self._with_retries(attempt)

    async def get_payload(self, job_id: str) -> dict[str, Any]:
        response = await self._request("GET", f"{_API_PREFIX}/{job_id}/payload/")
        try:
            data = response.json()
        except ValueError as exc:
            raise TerminalIngestionError("payload is not valid JSON") from exc
        if not isinstance(data, dict):
            raise TerminalIngestionError("payload is not an object")
        return data

    async def get_content(self, job_id: str, *, max_bytes: int) -> bytes:
        path = f"{_API_PREFIX}/{job_id}/content/"

        async def attempt() -> bytes:
            try:
                async with self._http.stream(
                    "GET",
                    self._base_url + path,
                    headers=self._signed_headers("GET", path, b""),
                ) as response:
                    _raise_for_status(response)
                    buffer = bytearray()
                    async for part in response.aiter_bytes():
                        buffer.extend(part)
                        if len(buffer) > max_bytes:
                            raise ContentTooLargeError("document exceeds the size limit")
                    return bytes(buffer)
            except httpx.TransportError as exc:
                raise TransientIngestionError("django content stream interrupted") from exc

        return await self._with_retries(attempt)

    async def report_status(self, job_id: str, update: StatusUpdate) -> None:
        await self._request(
            "PATCH",
            f"{_API_PREFIX}/{job_id}/status/",
            json_body=update.model_dump(exclude_none=True),
        )

    async def get_active_source_ids(self, organisation_id: str) -> list[str]:
        """Source ids that the vector store should still hold (reconciler, §6.5)."""
        response = await self._request(
            "GET", f"{_ORG_API_PREFIX}/{organisation_id}/active-sources/"
        )
        try:
            data = response.json()
        except ValueError as exc:
            raise TerminalIngestionError("active-sources is not valid JSON") from exc
        sources = data.get("sources") if isinstance(data, dict) else None
        if not isinstance(sources, list):
            raise TerminalIngestionError("active-sources has no sources list")
        source_ids: list[str] = []
        for entry in sources:
            if not isinstance(entry, dict) or not isinstance(entry.get("source_id"), str):
                raise TerminalIngestionError("active-sources entry is malformed")
            source_ids.append(entry["source_id"])
        return source_ids
```

### 8.6 `ai/src/modules/knowledge/ingestion/purge.py` — new file

```python
"""Purge of vector-store rows for a removed scope, and the nightly reconciler (Task 7.09).

Django enqueues `knowledge.purge` for three scopes: `source` (archived or removed
source), `document` (deleted document) and `organisation` (purged organisation).
`run_purge` validates the message, then deletes inside one transaction with
app.org_id set, so row-level security applies.

Fail closed: an invalid message is refused as terminal and deletes nothing. The
reconciler stops before any delete if Django cannot be reached.

RECONCILE_ALERT_THRESHOLD is a module constant pending owner decision 6 (§7).
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from src.infrastructure.config import get_settings
from src.modules.knowledge.ingestion.budget import delete_org_budget_rows
from src.modules.knowledge.ingestion.django_client import DjangoInternalClient
from src.modules.knowledge.ingestion.errors import TerminalIngestionError
from src.modules.knowledge.store.repository import ChunkRepository

logger = logging.getLogger(__name__)

SCHEMA_VERSION = 1
SCOPES = frozenset({"source", "document", "organisation"})
RECONCILE_ALERT_THRESHOLD = 100


@asynccontextmanager
async def _session_scope() -> AsyncIterator[AsyncSession]:
    """One NullPool engine per call, disposed on exit (as in worker._engine_scope)."""
    settings = get_settings()
    if settings.ai_database_url is None:
        raise RuntimeError("AI_DATABASE_URL is required to run the purge.")
    engine = create_async_engine(
        settings.ai_database_url.get_secret_value(),
        poolclass=NullPool,
        pool_pre_ping=True,
    )
    try:
        async with AsyncSession(engine, expire_on_commit=False) as session:
            yield session
    finally:
        await engine.dispose()


def _uuid_or_refuse(value: object) -> str:
    try:
        return str(uuid.UUID(str(value)))
    except (TypeError, ValueError) as exc:
        raise TerminalIngestionError("purge identifier is not a UUID") from exc


def _parse(message: dict) -> tuple[str, str, str | None]:
    if message.get("schema_version") != SCHEMA_VERSION:
        raise TerminalIngestionError("unsupported purge schema version")
    scope = message.get("scope")
    if scope not in SCOPES:
        raise TerminalIngestionError("unknown purge scope")
    organisation_id = _uuid_or_refuse(message.get("organisation_id"))
    if scope == "organisation":
        return scope, organisation_id, None
    return scope, organisation_id, _uuid_or_refuse(message.get("target_id"))


async def _purge(scope: str, organisation_id: str, target_id: str | None) -> None:
    async with _session_scope() as session, session.begin():
        repo = ChunkRepository(session)
        if scope == "source":
            await repo.delete_source_chunks(organisation_id=organisation_id, source_id=target_id)
        elif scope == "document":
            await repo.delete_document_chunks(
                organisation_id=organisation_id, document_id=target_id
            )
        else:
            await repo.delete_org_chunks(organisation_id=organisation_id)
            await delete_org_budget_rows(session, organisation_id=organisation_id)


def run_purge(message: dict) -> None:
    """Validate and carry out one purge. Transient errors propagate for retry."""
    scope, organisation_id, target_id = _parse(message)
    asyncio.run(_purge(scope, organisation_id, target_id))


async def fetch_active_sources(organisation_id: str) -> list[str]:
    async with DjangoInternalClient.from_settings() as client:
        return await client.get_active_source_ids(organisation_id)


async def _reconcile(organisation_id: str) -> int:
    active_source_ids = await fetch_active_sources(organisation_id)
    async with _session_scope() as session, session.begin():
        removed = await ChunkRepository(session).delete_orphaned_chunks(
            organisation_id=organisation_id,
            active_source_ids=active_source_ids,
        )
    if removed > RECONCILE_ALERT_THRESHOLD:
        logger.warning(
            "knowledge.reconciler.orphans_over_threshold",
            extra={
                "organisation_id": organisation_id,
                "removed": removed,
                "threshold": RECONCILE_ALERT_THRESHOLD,
            },
        )
    return removed


def reconcile_organisation(*, organisation_id: object) -> int:
    """Delete vector rows for sources Django no longer holds active. Returns the count."""
    return asyncio.run(_reconcile(_uuid_or_refuse(organisation_id)))
```

### 8.7 `ai/src/modules/knowledge/ingestion/worker.py` — full file

```python
"""Celery application and ingestion tasks for the knowledge queue (Option 1).

Flow: knowledge.crawl_and_extract -> knowledge.chunk_and_embed, both on the
`knowledge_ingestion` queue. knowledge.purge runs on the same queue (Task 7.09).

- Transient failures retry with exponential backoff and full jitter, up to
  MAX_RETRIES. After the last retry the job is reported failed.
- Terminal failures and unexpected errors are reported failed and not retried.
- A malformed message has no trusted job id, so it is logged and dropped; the
  outbox sweeper fails the job on timeout.
- A purge that is refused as terminal is logged with its error code only. A
  transient purge failure retries; once exhausted it is logged, and the nightly
  reconciler is the backstop for rows that survive.

Each stage runs in one asyncio.run with a NullPool engine disposed in finally.
Only the Celery worker process imports this module; the FastAPI app must not,
because building the app reads required AI_CELERY_BROKER_URL.
"""

from __future__ import annotations

import asyncio
import logging
import random
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from celery import Celery
from celery.exceptions import SoftTimeLimitExceeded
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.pool import NullPool

from src.infrastructure.config import get_settings
from src.modules.knowledge.ingestion import purge as purge_mod
from src.modules.knowledge.ingestion import stages
from src.modules.knowledge.ingestion.errors import (
    IngestionError,
    TerminalIngestionError,
    TransientIngestionError,
    failure_code,
)
from src.modules.knowledge.ingestion.messages import IngestionJobMessage, parse_message

logger = logging.getLogger(__name__)

QUEUE_NAME = "knowledge_ingestion"
MAX_RETRIES = 3
BACKOFF_BASE_SECONDS = 5
BACKOFF_MAX_SECONDS = 300

CRAWL_SOFT_LIMIT_SECONDS = 150
CRAWL_HARD_LIMIT_SECONDS = 180
CHUNK_SOFT_LIMIT_SECONDS = 600
CHUNK_HARD_LIMIT_SECONDS = 660


def _build_celery_app() -> Celery:
    settings = get_settings()
    if settings.celery_broker_url is None:
        raise RuntimeError("AI_CELERY_BROKER_URL is required to run the knowledge worker.")
    app = Celery("sharppace_ai", broker=settings.celery_broker_url.get_secret_value())
    app.conf.update(
        task_acks_late=True,
        task_reject_on_worker_lost=True,
        worker_prefetch_multiplier=1,
        worker_max_tasks_per_child=50,
        task_default_queue=QUEUE_NAME,
        task_routes={"knowledge.*": {"queue": QUEUE_NAME}},
        task_serializer="json",
        accept_content=["json"],
        result_serializer="json",
        task_ignore_result=True,
        timezone="UTC",
        enable_utc=True,
    )
    return app


celery_app = _build_celery_app()


@asynccontextmanager
async def _engine_scope() -> AsyncIterator[AsyncEngine]:
    settings = get_settings()
    if settings.ai_database_url is None:
        raise RuntimeError("AI_DATABASE_URL is required to run the knowledge worker.")
    engine = create_async_engine(
        settings.ai_database_url.get_secret_value(),
        poolclass=NullPool,
        pool_pre_ping=True,
    )
    try:
        yield engine
    finally:
        await engine.dispose()


_STAGE_RUNNERS = {
    "crawl_and_extract": stages.run_crawl_and_extract,
    "chunk_and_embed": stages.run_chunk_and_embed,
}


async def _run_stage(stage_name: str, message: IngestionJobMessage) -> None:
    runner = _STAGE_RUNNERS[stage_name]
    async with _engine_scope() as engine:
        await runner(message, engine=engine)


def _backoff_seconds(retries: int) -> float:
    """Exponential backoff with full jitter, capped at BACKOFF_MAX_SECONDS."""
    ceiling = min(BACKOFF_MAX_SECONDS, BACKOFF_BASE_SECONDS * (2**retries))
    return random.uniform(0, ceiling)


def _record_failure(message: IngestionJobMessage, code: str) -> None:
    """Report a failed job to Django. If the report itself fails, log the code only;
    the outbox sweeper marks the job failed on timeout."""
    try:
        asyncio.run(stages.report_failure(message, error_code=code))
    except Exception:
        logger.error(
            "knowledge.ingestion.failure_report_failed",
            extra={"error_code": code, "job_id": str(message.job_id)},
        )


def _run_task(task: Any, payload: dict, stage_name: str) -> IngestionJobMessage | None:
    """Run one stage. Returns the parsed message on success, None otherwise."""
    try:
        message = parse_message(payload)
    except TerminalIngestionError as exc:
        logger.error(
            "knowledge.ingestion.malformed_message",
            extra={"error_code": exc.error_code, "stage": stage_name},
        )
        return None

    try:
        asyncio.run(_run_stage(stage_name, message))
        return message
    except TransientIngestionError as exc:
        if task.request.retries < MAX_RETRIES:
            # Re-queues this same stage with a jittered countdown.
            raise task.retry(
                exc=exc, countdown=_backoff_seconds(task.request.retries)
            )
        _record_failure(message, "transient_exhausted")
        return None
    except SoftTimeLimitExceeded:
        _record_failure(message, "time_limit")
        return None
    except IngestionError as exc:
        _record_failure(message, failure_code(exc))
        return None
    except Exception as exc:
        # Not retried: a retry would repeat a programming error. Only the type is logged.
        logger.error(
            "knowledge.ingestion.unexpected_error",
            extra={"error_type": type(exc).__name__},
        )
        _record_failure(message, "unexpected")
        return None


def _enqueue_chunk_stage(message: IngestionJobMessage, payload: dict) -> None:
    try:
        chunk_and_embed.apply_async(args=[payload], queue=QUEUE_NAME)
    except Exception:
        _record_failure(message, "enqueue_failed")


@celery_app.task(
    name="knowledge.crawl_and_extract",
    bind=True,
    max_retries=MAX_RETRIES,
    soft_time_limit=CRAWL_SOFT_LIMIT_SECONDS,
    time_limit=CRAWL_HARD_LIMIT_SECONDS,
)
def crawl_and_extract(self, payload: dict) -> None:
    message = _run_task(self, payload, "crawl_and_extract")
    if message is not None:
        _enqueue_chunk_stage(message, payload)


@celery_app.task(
    name="knowledge.chunk_and_embed",
    bind=True,
    max_retries=MAX_RETRIES,
    soft_time_limit=CHUNK_SOFT_LIMIT_SECONDS,
    time_limit=CHUNK_HARD_LIMIT_SECONDS,
)
def chunk_and_embed(self, payload: dict) -> None:
    _run_task(self, payload, "chunk_and_embed")


@celery_app.task(name="knowledge.purge", bind=True, max_retries=MAX_RETRIES)
def purge(self, **message: Any) -> None:
    """Django sends the purge message as kwargs (schema_version, organisation_id,
    scope, target_id). Keyword-only so a malformed message cannot shift arguments."""
    try:
        purge_mod.run_purge(message)
    except TransientIngestionError as exc:
        if self.request.retries < MAX_RETRIES:
            raise self.retry(exc=exc, countdown=_backoff_seconds(self.request.retries))
        logger.error(
            "knowledge.purge.transient_exhausted",
            extra={"scope": message.get("scope")},
        )
    except TerminalIngestionError as exc:
        logger.error(
            "knowledge.purge.refused",
            extra={"error_code": exc.error_code, "scope": message.get("scope")},
        )
```

---

## 9. Test mapping

| Requirement | Test | File | Expected after incorporation |
|---|---|---|---|
| Source removal enqueues purge on commit | `test_removing_a_source_enqueues_a_source_purge_on_commit` | `backend/app/knowledge/tests/test_purge.py` | Pass (already) |
| No purge before commit | `test_no_purge_is_sent_before_the_transaction_commits` | same | Pass (already) |
| Rolled-back archive enqueues nothing | `test_failed_archive_rolls_back_and_enqueues_nothing` | same | Pass (already) |
| KB archive purges active sources only | `test_archiving_a_knowledge_base_purges_each_active_source_only` | same | Pass (already) |
| Purge names only the requesting organisation (defect §1.2) | `test_purge_message_names_only_the_requesting_organisation` | same | **Pass after fix** (currently fails) |
| Document delete marks deleted and purges its chunks | `test_deleting_a_document_marks_it_deleted_and_enqueues_a_document_purge` | same | Pass after §8.2 |
| Org purge archives and enqueues one org message | `test_purging_an_organisation_archives_its_knowledge_and_enqueues_org_purge` | same | Pass after §8.2 |
| Expired file deleted after grace | `test_stored_file_is_deleted_once_its_grace_period_has_passed` | same | Pass after §8.1 |
| Fresh file kept within grace | `test_stored_file_inside_its_grace_period_is_kept` | same | Pass after §8.1 |
| Outbox does not re-send a stamped job | `test_outbox_sweep_does_not_resend_a_job_already_stamped` | `backend/app/knowledge/tests/test_tasks.py` | Pass (already) |
| Outbox ignores a completed job | `test_outbox_sweep_ignores_a_completed_job` | same | Pass (already) |
| Failed dispatch leaves job for sweeper | `test_failed_dispatch_leaves_the_job_unstamped_for_the_sweeper` | same | Pass (already) |
| Task registered on ingest queue | `test_purge_task_is_registered_on_the_ingest_queue` | `ai/tests/unit/test_purge_consumer.py` | Pass after §8.7 |
| Source purge deletes only that source | `test_source_purge_deletes_only_that_source_in_its_org` | same | Pass after §8.3, §8.6 |
| Org purge deletes chunks and budget rows (F.4) | `test_organisation_purge_deletes_chunks_and_budget_rows` | same | Pass after §8.4, §8.6 |
| Unknown scope refused, nothing deleted | `test_unknown_scope_is_terminal_and_deletes_nothing` | same | Pass after §8.6 |
| Transient AI fault raised for retry | `test_transient_ai_fault_is_raised_as_transient_for_retry` | same | Pass after §8.6 |
| Reconciler deletes rows of inactive sources | `test_reconciler_deletes_rows_whose_source_is_no_longer_active` | same | Pass after §8.3, §8.5, §8.6 |
| Reconciler alerts over threshold | `test_reconciler_alerts_when_deletions_exceed_the_threshold` | same | Pass after §8.6 |

**Expected full result after incorporation:** backend 1,379 + 5 = all passing (the 5 currently red become green); AI unit suite 293 + 7 = all passing. Both test runs must be reported with the actual numbers, not these projections.

**Note on the coverage gate:** the backend runner's 80% gate was already failing before this work (72.4%). This proposal does not fix that gate. It is recorded separately so the purge changes are not blamed for it.

---

## 10. Verification plan (after incorporation)
1. `.\scripts\run-backend-tests.ps1` (repo root) — report the actual counts.
2. `python -m pytest tests/unit/test_purge_consumer.py tests/unit/test_worker.py -q` from `ai/`.
3. `python -m pytest --cov=src -q` from `ai/` (full AI suite).
4. `python -m ruff check` and `python -m ruff format --check` on every changed file.
5. Confirm the §1.2 fix by reading the purge message from a real archive in the test database (the organisation kwarg must be a UUID).

---

## 10a. Deviations from the approved plan
No approved design is changed. Two deviations from outside guidance are recorded for decision:
1. The purge message carries one scope per message, not Amos's list-of-ids pattern (§2, decision 4).
2. The reconciler is keyed on source, not (source, version). This fixes a race found while writing the tests (§1.3), and the reconciler tests were updated to match before implementation.

---

AWAITING PROJECT-OWNER APPROVAL — DO NOT IMPLEMENT DIRECTLY IN IDE.
