# Task 7.02 wiring: Django side (Option A proposal)

Status: APPROVED by the project owner. Decisions D1–D8 adopted at the recommended defaults (section 2). The owner incorporates the backend code and applies migration `0003`; the assistant does not edit `backend/app` code. Nothing in `backend/` has been changed by the assistant.
Branch: `phase-07`. Scope: Task 7.02 (website ingestion), Slice B.2 (wiring). Domain verification (7.02b) is a separate proposal and is not covered here.

Design (approved direction "Go with option A"): one `KnowledgeDocument` per crawled page, created through a signed internal endpoint by the AI crawl stage. Pages are linked to the crawl job, not to a single document.

## 1. Sources consulted (CLAUDE.md section 8a)

| Source | What it says | How this proposal uses it |
|---|---|---|
| `amos-remote` `list_doc_sources` | Packs: AmosDrf, AmosFastapi, AmosFrontend, AmosLanggraph, AmosMobile, AmosMui, AmosProduction, AmosTerraform. | Selected AmosDrf and AmosFastapi as the matching packs. |
| AmosDrf `amos-drf-service-pattern.md` | Business logic in `services.py`; a class with a single `run()` entry point. | Kept the project's approved function-based services (`@transaction.atomic`, already in `services.py`). Recorded as a deliberate difference, not a silent change. |
| AmosDrf `amos-drf-view-viewset.md` | Thin views; `authentication_classes` and `permission_classes` declared on every view. | Views stay thin. The internal views keep `authentication_classes = []` and the signature check, as already approved. |
| AmosDrf `amos-drf-response-envelope.md` | OneUp-style `ok` / `message` / `results` envelope, only for projects that use it. | Not adopted. Internal signed endpoints keep their current plain shapes. The front-end envelope is an open decision (CLAUDE.md section 3). Raised as owner decision D8. |
| AmosFastapi `amos-fastapi-api-auth-contract.md` | Envelope and error contract for a React page to call; Pydantic validation at the boundary. | Applies to front-end-facing APIs only. The AI-to-Django routes are internal. Not adopted for these routes (D8). |
| Project `CLAUDE.md` sections 2, 4, 6, 10 | Process, tenant isolation, fail closed, migrations proposed not generated. | Followed: migration shown in Markdown only, org checks in service and model, signed routes. |
| Project test files written this turn (`backend/app/knowledge/tests/test_website_pages.py`, `helpers.py`) | Black-box contract for routes, fields, states. | The field names, routes and status rules below match those tests. |
| Existing project code (read in full this turn) | `models.py`, `services.py`, `views.py`, `serializers.py`, `urls.py` | Base for every full file below. |
| Context7 (`httpx`, pinned 0.29.0) | Not re-queried this turn. | No new library API is introduced on the Django side. |
| DRF `DateTimeField` formatting | Not queried. | The payload uses an explicit `isoformat()` method field, so the output does not depend on library formatting. |

## 2. Decisions (adopted at the recommended defaults, owner approved)

| # | Decision | Default in this proposal | Why |
|---|---|---|---|
| D1 | Retire `test_website_refused_in_slice_a` in `ai/tests/unit/test_stages.py` | Replaced by the website tests in `test_website_stages.py`. Not deleted by the assistant. | It encodes the Slice A boundary, which this change removes. CLAUDE.md section 4 item 9: no silent deletion. |
| D2 | Page text cap 512 KiB | Constant `PAGE_MAX_BYTES` in `services.py`, plus a serializer `max_length` in characters. | Keeps the body well under Django `DATA_UPLOAD_MAX_MEMORY_SIZE` (2.5 MB) when JSON is sent unescaped. A settings knob can follow if the owner wants one. |
| D3 | Crawl stage budget 100 s | Set in the AI stage (`CRAWL_BUDGET_S`), below the 150 s soft limit. | Keeps the crawl inside the worker's time limit (see AI proposal). |
| D4 | Dedupe scope changes from source to job | Identical text is unique per crawl job (`kdoc_page_job_sha_unique`), not per source. The source-level constraint excludes pages. | Otherwise a refresh of unchanged text on a page that is still active would violate the source-level constraint, and a refresh could never store a page whose text is unchanged. **This is a real schema change: owner must approve.** |
| D5 | Refresh domain gate runs before the cooldown | Unverified website refresh raises `DomainValidationError` (400) first. | An unverified source should fail on the reason that matters, not on cooldown. |
| D6 | `fetched_at` output | Explicit `isoformat()` method field. | Predictable output for the AI client and the tests. |
| D7 | `pages_failed` on the status callback | Accepted and stored, as already on the model. | Needed so the job shows refused and skipped pages. |
| D8 | Response shapes of internal routes | Plain JSON as today, no `ok` envelope. | The envelope is an open owner decision (CLAUDE.md section 3). |

## 3. Behaviour summary

- `POST /api/v1/knowledge/internal/jobs/<job>/pages/` (signed). Creates one page for a website job. Returns 201 when created, 200 when the same URL and hash are retried or identical text is already stored for the job (`duplicate: true`). Returns 409 for a document job, a completed job, or different content under the same URL. Returns 400 for a hash mismatch or text over the cap.
- `GET /api/v1/knowledge/internal/jobs/<job>/pages/<page>/content/` (signed). Streams the stored text of one page. A page that belongs to another job returns 404.
- `GET /api/v1/knowledge/internal/jobs/<job>/payload/`. For a website job: `document` is `null`, plus `website` (`source_url`, `allowed_domains`, `domain_verified`) and `pages` (each `id`, `source_url`, `content_sha256`, `fetched_at`). Document jobs are unchanged.
- `PATCH .../status/` accepts `pages_failed`.
- `apply_job_status` for a website job: pages of this job follow the job's state. On success the pages become AVAILABLE and older AVAILABLE pages of the same source become SUPERSEDED. On failure this job's pages become FAILED.
- `refresh_source` for a website source: no document is attached, the idempotency key uses the source id, and an unverified domain is refused.

## 4. Files (full, flat)

### 4.1 `backend/app/knowledge/models.py`

```python
"""Knowledge-domain metadata models (Tasks 4.04–4.07, 7.02)."""

import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import CheckConstraint, Q, UniqueConstraint
from django.db.models.functions import Lower

from core.tenancy import TenantOwnedModel

_STAGE_VALUES = ["pending", "running", "succeeded", "failed", "skipped"]


class KnowledgeBase(TenantOwnedModel):
    """A tenant's named collection of knowledge sources (Task 4.04)."""

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        ARCHIVED = "archived", "Archived"

    public_id = models.UUIDField(unique=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True, default="")
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.ACTIVE)
    embedding_model_key = models.CharField(
        max_length=100, default="amazon.titan-embed-text-v2:0@1024"
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="knowledge_bases_created",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="knowledge_bases_updated",
    )

    class Meta:
        ordering = ["name"]
        constraints = [
            UniqueConstraint(
                Lower("name"),
                "organisation",
                condition=Q(status="active"),
                name="kb_name_per_org_unique",
            ),
            UniqueConstraint(fields=["organisation", "id"], name="kb_org_id_key"),
            CheckConstraint(
                condition=Q(status__in=["active", "archived"]), name="kb_status_valid"
            ),
        ]
        indexes = [
            models.Index(fields=["organisation", "status"], name="kb_org_status_idx"),
        ]

    def __str__(self):
        return self.name


class KnowledgeSource(TenantOwnedModel):
    """A configured knowledge source: website, document, or manual (Task 4.05)."""

    class SourceType(models.TextChoices):
        WEBSITE = "website", "Website"
        DOCUMENT = "document", "Document"
        MANUAL = "manual", "Manual"

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        ARCHIVED = "archived", "Archived"

    class RefreshStatus(models.TextChoices):
        NEVER = "never", "Never processed"
        QUEUED = "queued", "Queued"
        PROCESSING = "processing", "Processing"
        SUCCEEDED = "succeeded", "Succeeded"
        FAILED = "failed", "Failed"

    public_id = models.UUIDField(unique=True, default=uuid.uuid4, editable=False)
    knowledge_base = models.ForeignKey(
        "knowledge.KnowledgeBase",
        on_delete=models.CASCADE,
        related_name="sources",
        db_constraint=False,
    )
    source_type = models.CharField(max_length=16, choices=SourceType.choices)
    name = models.CharField(max_length=255)
    display_title = models.CharField(max_length=255, blank=True, default="")
    original_location = models.TextField(blank=True, default="")
    config = models.JSONField(default=dict, blank=True)
    domain_verified_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.ACTIVE)
    refresh_status = models.CharField(
        max_length=16, choices=RefreshStatus.choices, default=RefreshStatus.NEVER
    )
    last_successful_processing_at = models.DateTimeField(null=True, blank=True)
    last_error = models.TextField(blank=True, default="")
    warning_message = models.TextField(blank=True, default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="knowledge_sources_created",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="knowledge_sources_updated",
    )

    class Meta:
        ordering = ["name"]
        constraints = [
            UniqueConstraint(fields=["organisation", "id"], name="ksource_org_id_key"),
            CheckConstraint(
                condition=Q(source_type__in=["website", "document", "manual"]),
                name="ksource_type_valid",
            ),
            CheckConstraint(
                condition=Q(status__in=["active", "archived"]), name="ksource_status_valid"
            ),
            CheckConstraint(
                condition=Q(
                    refresh_status__in=["never", "queued", "processing", "succeeded", "failed"]
                ),
                name="ksource_refresh_valid",
            ),
        ]
        indexes = [
            models.Index(fields=["organisation", "knowledge_base"], name="ksource_org_kb_idx"),
            models.Index(fields=["organisation", "status"], name="ksource_org_status_idx"),
        ]

    def _validate_tenant_consistency(self):
        if (
            self.knowledge_base_id is not None
            and self.knowledge_base.organisation_id != self.organisation_id
        ):
            raise ValidationError(
                "KnowledgeSource must belong to the same organisation as its KnowledgeBase."
            )

    def clean(self):
        super().clean()
        self._validate_tenant_consistency()

    def save(self, *args, **kwargs):
        if not self.display_title:
            self.display_title = self.name
        self._validate_tenant_consistency()
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class KnowledgeDocument(TenantOwnedModel):
    """Metadata and opaque storage_key for an uploaded document, a manual text, or one
    crawled website page (Tasks 4.06, 7.02). A page has crawl_job and source_url set."""

    class ProcessingState(models.TextChoices):
        PENDING = "pending", "Pending"
        EXTRACTING = "extracting", "Extracting"
        CHUNKING = "chunking", "Chunking"
        EMBEDDING = "embedding", "Embedding"
        AVAILABLE = "available", "Available"
        FAILED = "failed", "Failed"
        SUPERSEDED = "superseded", "Superseded"
        DELETED = "deleted", "Deleted"

    public_id = models.UUIDField(unique=True, default=uuid.uuid4, editable=False)
    source = models.ForeignKey(
        "knowledge.KnowledgeSource",
        on_delete=models.CASCADE,
        related_name="documents",
        db_constraint=False,
    )
    file_name = models.CharField(max_length=255)
    mime_type = models.CharField(max_length=100, blank=True, default="")
    file_size = models.PositiveBigIntegerField(default=0)
    content_sha256 = models.CharField(max_length=64)
    storage_key = models.CharField(max_length=1024, blank=True, default="")
    processing_state = models.CharField(
        max_length=16, choices=ProcessingState.choices, default=ProcessingState.PENDING
    )
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="knowledge_documents_uploaded",
    )
    source_url = models.CharField(max_length=2048, blank=True, default="")
    fetched_at = models.DateTimeField(null=True, blank=True)
    crawl_job = models.ForeignKey(
        "knowledge.KnowledgeIngestionJob",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="pages",
        db_constraint=False,
    )

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            UniqueConstraint(
                fields=["organisation", "source", "content_sha256"],
                condition=~Q(processing_state__in=["superseded", "failed", "deleted"])
                & Q(crawl_job__isnull=True),
                name="kdoc_org_src_sha_active_unique",
            ),
            UniqueConstraint(
                fields=["crawl_job", "source_url"],
                condition=Q(crawl_job__isnull=False),
                name="kdoc_page_job_url_unique",
            ),
            UniqueConstraint(
                fields=["crawl_job", "content_sha256"],
                condition=Q(crawl_job__isnull=False),
                name="kdoc_page_job_sha_unique",
            ),
            UniqueConstraint(fields=["organisation", "id"], name="kdoc_org_id_key"),
            CheckConstraint(
                condition=Q(
                    processing_state__in=[
                        "pending",
                        "extracting",
                        "chunking",
                        "embedding",
                        "available",
                        "failed",
                        "superseded",
                        "deleted",
                    ]
                ),
                name="kdoc_state_valid",
            ),
            CheckConstraint(
                condition=Q(crawl_job__isnull=True) | ~Q(source_url=""),
                name="kdoc_page_has_url",
            ),
        ]
        indexes = [
            models.Index(
                fields=["organisation", "source", "processing_state"],
                name="kdoc_org_src_state_idx",
            ),
        ]

    def _validate_tenant_consistency(self):
        if self.source_id is not None and self.source.organisation_id != self.organisation_id:
            raise ValidationError(
                "KnowledgeDocument must belong to the same organisation as its source."
            )
        if self.crawl_job_id is not None and self.crawl_job.organisation_id != self.organisation_id:
            raise ValidationError("A page must belong to the same organisation as its crawl job.")

    def clean(self):
        super().clean()
        self._validate_tenant_consistency()

    def save(self, *args, **kwargs):
        self._validate_tenant_consistency()
        super().save(*args, **kwargs)

    def __str__(self):
        return self.file_name


class KnowledgeIngestionJob(TenantOwnedModel):
    """Per-stage ingestion/refresh run record with outbox & heartbeat tracking (Task 4.07)."""

    class StageStatus(models.TextChoices):
        PENDING = "pending", "Pending"
        RUNNING = "running", "Running"
        SUCCEEDED = "succeeded", "Succeeded"
        FAILED = "failed", "Failed"
        SKIPPED = "skipped", "Skipped"

    public_id = models.UUIDField(unique=True, default=uuid.uuid4, editable=False)
    source = models.ForeignKey(
        "knowledge.KnowledgeSource",
        on_delete=models.CASCADE,
        related_name="ingestion_jobs",
        db_constraint=False,
    )
    document = models.ForeignKey(
        "knowledge.KnowledgeDocument",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="ingestion_jobs",
        db_constraint=False,
    )
    processing_version = models.PositiveIntegerField(default=1)
    extraction_status = models.CharField(
        max_length=16, choices=StageStatus.choices, default=StageStatus.PENDING
    )
    chunking_status = models.CharField(
        max_length=16, choices=StageStatus.choices, default=StageStatus.PENDING
    )
    embedding_status = models.CharField(
        max_length=16, choices=StageStatus.choices, default=StageStatus.PENDING
    )
    pages_processed = models.PositiveIntegerField(default=0)
    pages_failed = models.PositiveIntegerField(default=0)
    chunk_count = models.PositiveIntegerField(default=0)
    failure_reason = models.TextField(blank=True, default="")
    idempotency_key = models.CharField(max_length=255, blank=True, default="")
    dispatched_at = models.DateTimeField(null=True, blank=True)
    last_heartbeat_at = models.DateTimeField(null=True, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="knowledge_jobs_created",
    )

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            CheckConstraint(
                condition=Q(extraction_status__in=_STAGE_VALUES), name="kjob_extraction_valid"
            ),
            CheckConstraint(
                condition=Q(chunking_status__in=_STAGE_VALUES), name="kjob_chunking_valid"
            ),
            CheckConstraint(
                condition=Q(embedding_status__in=_STAGE_VALUES), name="kjob_embedding_valid"
            ),
            CheckConstraint(
                condition=Q(processing_version__gte=1), name="kjob_version_gte_1"
            ),
            UniqueConstraint(
                fields=["organisation", "idempotency_key"],
                condition=~Q(idempotency_key=""),
                name="kjob_org_idem_unique",
            ),
        ]
        indexes = [
            models.Index(fields=["organisation", "source"], name="kjob_org_source_idx"),
            models.Index(fields=["dispatched_at"], name="kjob_outbox_idx"),
        ]

    def _validate_tenant_consistency(self):
        if self.source_id is not None and self.source.organisation_id != self.organisation_id:
            raise ValidationError("Ingestion job source must belong to the same organisation.")
        if self.document_id is not None:
            if self.document.organisation_id != self.organisation_id:
                raise ValidationError("Ingestion job document must belong to the same organisation.")
            if self.source_id is not None and self.document.source_id != self.source_id:
                raise ValidationError("Ingestion job document must belong to the same source.")

    def clean(self):
        super().clean()
        self._validate_tenant_consistency()

    def save(self, *args, **kwargs):
        self._validate_tenant_consistency()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"job:{self.public_id} source:{self.source_id} v{self.processing_version}"
```

### 4.2 `backend/app/knowledge/migrations/0003_website_pages.py` (new, NOT generated; for review)

```python
"""Task 7.02 wiring: one KnowledgeDocument per crawled page (Option A).

Schema change, proposed for owner review (CLAUDE.md section 4 item 10).
Rollback: see the proposal, section 5.
"""

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("knowledge", "0002_composite_fks"),
    ]

    operations = [
        migrations.AddField(
            model_name="knowledgedocument",
            name="source_url",
            field=models.CharField(blank=True, default="", max_length=2048),
        ),
        migrations.AddField(
            model_name="knowledgedocument",
            name="fetched_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="knowledgedocument",
            name="crawl_job",
            field=models.ForeignKey(
                blank=True,
                null=True,
                db_constraint=False,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="pages",
                to="knowledge.knowledgeingestionjob",
            ),
        ),
        migrations.RemoveConstraint(
            model_name="knowledgedocument",
            name="kdoc_org_src_sha_active_unique",
        ),
        migrations.AddConstraint(
            model_name="knowledgedocument",
            constraint=models.UniqueConstraint(
                condition=~models.Q(processing_state__in=["superseded", "failed", "deleted"])
                & models.Q(crawl_job__isnull=True),
                fields=("organisation", "source", "content_sha256"),
                name="kdoc_org_src_sha_active_unique",
            ),
        ),
        migrations.AddConstraint(
            model_name="knowledgedocument",
            constraint=models.UniqueConstraint(
                condition=models.Q(crawl_job__isnull=False),
                fields=("crawl_job", "source_url"),
                name="kdoc_page_job_url_unique",
            ),
        ),
        migrations.AddConstraint(
            model_name="knowledgedocument",
            constraint=models.UniqueConstraint(
                condition=models.Q(crawl_job__isnull=False),
                fields=("crawl_job", "content_sha256"),
                name="kdoc_page_job_sha_unique",
            ),
        ),
        migrations.AddConstraint(
            model_name="knowledgedocument",
            constraint=models.CheckConstraint(
                condition=models.Q(crawl_job__isnull=True) | ~models.Q(source_url=""),
                name="kdoc_page_has_url",
            ),
        ),
    ]
```

### 4.3 `backend/app/knowledge/serializers.py`

```python
"""Knowledge API serializers (Task 5.06, 7.02). Validate input and shape output only."""

from rest_framework import serializers

from knowledge.models import (
    KnowledgeBase,
    KnowledgeDocument,
    KnowledgeIngestionJob,
    KnowledgeSource,
)

PAGE_TEXT_MAX_CHARS = 512 * 1024


class KnowledgeBaseSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(source="public_id", read_only=True)

    class Meta:
        model = KnowledgeBase
        fields = ["id", "name", "description", "status", "embedding_model_key",
                  "created_at", "updated_at"]
        read_only_fields = fields


class KnowledgeBaseCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=255)
    description = serializers.CharField(required=False, allow_blank=True, default="")


class KnowledgeSourceSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(source="public_id", read_only=True)

    class Meta:
        model = KnowledgeSource
        fields = ["id", "source_type", "name", "display_title", "original_location",
                  "status", "refresh_status", "last_successful_processing_at",
                  "last_error", "warning_message", "created_at", "updated_at"]
        read_only_fields = fields


class KnowledgeSourceCreateSerializer(serializers.Serializer):
    source_type = serializers.ChoiceField(choices=["website", "manual"])
    name = serializers.CharField(max_length=255)
    original_location = serializers.CharField(required=False, allow_blank=True, default="")
    config = serializers.JSONField(required=False, default=dict)
    content = serializers.CharField(
        required=False, allow_blank=True, default="", max_length=256 * 1024
    )

    def validate(self, attrs):
        if attrs["source_type"] == "website":
            url = (attrs.get("original_location") or "").strip()
            if not url.lower().startswith(("http://", "https://")):
                raise serializers.ValidationError(
                    {"original_location": "A website source needs an http(s) URL."}
                )
            domains = (attrs.get("config") or {}).get("allowed_domains")
            if not isinstance(domains, list) or not domains:
                raise serializers.ValidationError(
                    {"config": "A website source needs a non-empty config.allowed_domains."}
                )
        if attrs["source_type"] == "manual" and not (attrs.get("content") or "").strip():
            raise serializers.ValidationError({"content": "Manual content must not be blank."})
        return attrs


class DocumentUploadSerializer(serializers.Serializer):
    file = serializers.FileField()
    name = serializers.CharField(required=False, allow_blank=True, default="")


class KnowledgeDocumentSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(source="public_id", read_only=True)

    class Meta:
        model = KnowledgeDocument
        fields = ["id", "file_name", "mime_type", "file_size", "processing_state",
                  "created_at", "updated_at"]
        read_only_fields = fields


class KnowledgeIngestionJobSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(source="public_id", read_only=True)

    class Meta:
        model = KnowledgeIngestionJob
        fields = ["id", "processing_version", "extraction_status", "chunking_status",
                  "embedding_status", "pages_processed", "pages_failed", "chunk_count",
                  "failure_reason", "started_at", "completed_at", "created_at"]
        read_only_fields = fields


class SourceStatusSerializer(serializers.Serializer):
    source = KnowledgeSourceSerializer()
    latest_job = KnowledgeIngestionJobSerializer(allow_null=True)
    documents = KnowledgeDocumentSerializer(many=True)


class InternalJobStatusSerializer(serializers.Serializer):
    """Body of the signed worker → Django callback (Appendix E StatusUpdate)."""

    _STAGE = ["running", "succeeded"]
    extraction_status = serializers.ChoiceField(choices=_STAGE, required=False)
    chunking_status = serializers.ChoiceField(choices=_STAGE, required=False)
    embedding_status = serializers.ChoiceField(choices=_STAGE, required=False)
    document_processing_state = serializers.ChoiceField(
        choices=["extracting", "chunking", "embedding", "available"], required=False
    )
    chunk_count = serializers.IntegerField(required=False, min_value=0)
    pages_processed = serializers.IntegerField(required=False, min_value=0)
    pages_failed = serializers.IntegerField(required=False, min_value=0)
    failure_reason = serializers.CharField(required=False, allow_blank=True, default="",
                                           max_length=64)
    mark_failed = serializers.BooleanField(required=False, default=False)


class InternalPageCreateSerializer(serializers.Serializer):
    """Body of the signed page callback. The text is not trimmed: the hash covers it exactly."""

    source_url = serializers.CharField(max_length=2048)
    content_sha256 = serializers.CharField(min_length=64, max_length=64)
    text = serializers.CharField(max_length=PAGE_TEXT_MAX_CHARS, trim_whitespace=False)
    fetched_at = serializers.DateTimeField()

    def validate_source_url(self, value):
        if not value.lower().startswith(("http://", "https://")):
            raise serializers.ValidationError("A page URL must be http(s).")
        return value


class InternalPageEntrySerializer(serializers.ModelSerializer):
    """One page in the signed payload the AI worker reads."""

    id = serializers.UUIDField(source="public_id", read_only=True)
    fetched_at = serializers.SerializerMethodField()

    class Meta:
        model = KnowledgeDocument
        fields = ["id", "source_url", "content_sha256", "fetched_at"]
        read_only_fields = fields

    def get_fetched_at(self, obj):
        return obj.fetched_at.isoformat() if obj.fetched_at else None
```

### 4.4 `backend/app/knowledge/services.py`

```python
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
        KnowledgeIngestionJob.objects.select_for_update()
        .select_related("source")
        .get(pk=job.pk)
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
```

### 4.5 `backend/app/knowledge/views.py`

```python
"""Knowledge API views (Task 5.06, 7.02). Thin: request → permission → serializer → service."""

from __future__ import annotations

from django.apps import apps
from django.core.files.storage import default_storage
from django.db.models import Max
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from rest_framework import status, viewsets
from rest_framework.authentication import SessionAuthentication
from rest_framework.decorators import action
from rest_framework.exceptions import AuthenticationFailed, NotFound
from rest_framework.generics import GenericAPIView
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from core import authorization
from core.permissions import require_permission
from core.tenancy import get_tenant_object_or_404
from core.throttles import TENANT_WRITE_THROTTLES
from knowledge import services
from knowledge.internal_auth import InternalAuthError, verify_internal_request
from knowledge.models import (
    KnowledgeBase,
    KnowledgeDocument,
    KnowledgeIngestionJob,
    KnowledgeSource,
)
from knowledge.serializers import (
    DocumentUploadSerializer,
    InternalJobStatusSerializer,
    InternalPageCreateSerializer,
    InternalPageEntrySerializer,
    KnowledgeBaseCreateSerializer,
    KnowledgeBaseSerializer,
    KnowledgeDocumentSerializer,
    KnowledgeIngestionJobSerializer,
    KnowledgeSourceCreateSerializer,
    KnowledgeSourceSerializer,
    SourceStatusSerializer,
)

KB_KEYS = {"list": "knowledge.view", "retrieve": "knowledge.view",
           "create": "knowledge.create", "archive": "knowledge.archive"}
KB_PERMS = {name: require_permission(key) for name, key in KB_KEYS.items()}
# Pages that the chunk stage must not read: the job's failed or replaced pages.
_PAGE_EXCLUDED_FROM_PAYLOAD = [
    KnowledgeDocument.ProcessingState.FAILED,
    KnowledgeDocument.ProcessingState.SUPERSEDED,
    KnowledgeDocument.ProcessingState.DELETED,
]


class KnowledgeBaseViewSet(viewsets.GenericViewSet):
    authentication_classes = [SessionAuthentication]
    throttle_classes = TENANT_WRITE_THROTTLES
    serializer_class = KnowledgeBaseSerializer
    lookup_field = "public_id"
    queryset = KnowledgeBase.objects.none()

    def get_permissions(self):
        perm = KB_PERMS.get(self.action)
        return [IsAuthenticated(), perm()] if perm else [IsAuthenticated()]

    def get_queryset(self):
        qs = KnowledgeBase.objects.filter(organisation=self.request.organisation).order_by("name")
        return authorization.filter_queryset_by_scope(
            membership=self.request.membership,
            permission_key=KB_KEYS.get(self.action, "knowledge.view"), queryset=qs,
        )

    def _get_kb(self, public_id):
        kb = get_tenant_object_or_404(self.get_queryset(), self.request.organisation,
                                      public_id=public_id)
        self.check_object_permissions(self.request, kb)
        return kb

    def list(self, request):
        page = self.paginate_queryset(self.get_queryset())
        return self.get_paginated_response(KnowledgeBaseSerializer(page, many=True).data)

    def create(self, request):
        serializer = KnowledgeBaseCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        kb = services.create_knowledge_base(
            organisation=request.organisation, actor=request.user,
            actor_membership=request.membership, **serializer.validated_data,
        )
        return Response(KnowledgeBaseSerializer(kb).data, status=status.HTTP_201_CREATED)

    def retrieve(self, request, public_id=None):
        return Response(KnowledgeBaseSerializer(self._get_kb(public_id)).data)

    @action(detail=True, methods=["post"])
    def archive(self, request, public_id=None):
        kb = services.archive_knowledge_base(
            knowledge_base=self._get_kb(public_id), actor=request.user,
            actor_membership=request.membership,
        )
        return Response(KnowledgeBaseSerializer(kb).data)


def _tenant_kb(request, public_id):
    return get_tenant_object_or_404(KnowledgeBase.objects.filter(
        organisation=request.organisation), request.organisation, public_id=public_id)


def _tenant_source(request, public_id):
    return get_tenant_object_or_404(KnowledgeSource.objects.filter(
        organisation=request.organisation), request.organisation, public_id=public_id)


class SourceListCreateView(GenericAPIView):
    authentication_classes = [SessionAuthentication]
    throttle_classes = TENANT_WRITE_THROTTLES
    serializer_class = KnowledgeSourceSerializer
    http_method_names = ["get", "post", "head", "options"]

    def get_permissions(self):
        key = "knowledge.view" if self.request.method == "GET" else "knowledge.source_create"
        return [IsAuthenticated(), require_permission(key)()]

    def get(self, request, public_id):
        kb = _tenant_kb(request, public_id)
        page = self.paginate_queryset(KnowledgeSource.objects.filter(
            organisation=request.organisation, knowledge_base=kb).order_by("name"))
        return self.get_paginated_response(KnowledgeSourceSerializer(page, many=True).data)

    def post(self, request, public_id):
        kb = _tenant_kb(request, public_id)
        serializer = KnowledgeSourceCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        source = services.add_source(
            knowledge_base=kb, actor=request.user, actor_membership=request.membership,
            **serializer.validated_data,
        )
        return Response(KnowledgeSourceSerializer(source).data, status=status.HTTP_201_CREATED)


class DocumentUploadView(GenericAPIView):
    authentication_classes = [SessionAuthentication]
    throttle_classes = TENANT_WRITE_THROTTLES
    parser_classes = [MultiPartParser]
    serializer_class = DocumentUploadSerializer
    permission_classes = [IsAuthenticated, require_permission("knowledge.source_create")]
    http_method_names = ["post", "head", "options"]

    def post(self, request, public_id):
        kb = _tenant_kb(request, public_id)
        serializer = DocumentUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        source, document = services.upload_document(
            knowledge_base=kb, actor=request.user, actor_membership=request.membership,
            uploaded_file=serializer.validated_data["file"],
            name=serializer.validated_data.get("name", ""),
        )
        return Response(
            {"source": KnowledgeSourceSerializer(source).data,
             "document": KnowledgeDocumentSerializer(document).data},
            status=status.HTTP_201_CREATED,
        )


class SourceRefreshView(GenericAPIView):
    authentication_classes = [SessionAuthentication]
    throttle_classes = TENANT_WRITE_THROTTLES
    permission_classes = [IsAuthenticated, require_permission("knowledge.ingest")]
    http_method_names = ["post", "head", "options"]

    def post(self, request, public_id):
        source = _tenant_source(request, public_id)
        job = services.refresh_source(source=source, actor=request.user,
                                      actor_membership=request.membership)
        return Response(KnowledgeIngestionJobSerializer(job).data,
                        status=status.HTTP_202_ACCEPTED)


class SourceStatusView(GenericAPIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, require_permission("knowledge.view")]
    http_method_names = ["get", "head", "options"]

    def get(self, request, public_id):
        source = _tenant_source(request, public_id)
        latest = KnowledgeIngestionJob.objects.filter(
            organisation=request.organisation, source=source).order_by("-created_at").first()
        documents = KnowledgeDocument.objects.filter(
            organisation=request.organisation, source=source).order_by("-created_at")
        data = SourceStatusSerializer({
            "source": source, "latest_job": latest, "documents": documents,
        }).data
        return Response(data)


class SourceDestroyView(GenericAPIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, require_permission("knowledge.archive")]
    http_method_names = ["delete", "head", "options"]

    def delete(self, request, public_id):
        source = _tenant_source(request, public_id)
        services.remove_source(source=source, actor=request.user,
                               actor_membership=request.membership)
        return Response(status=status.HTTP_204_NO_CONTENT)


class _InternalView(APIView):
    """Base for signed, session-less internal endpoints. Verifies before any DB read."""

    authentication_classes: list = []
    permission_classes = [AllowAny]

    def _verify(self, request):
        try:
            verify_internal_request(
                method=request.method, path=request.path,
                headers=request.META, body=request.body,
            )
        except InternalAuthError:
            raise AuthenticationFailed("invalid internal signature")


class InternalJobPayloadView(_InternalView):
    def get(self, request, public_id):
        self._verify(request)
        job = get_object_or_job_404(public_id)
        source = job.source
        document = job.document
        data = {
            "organisation_id": str(source.knowledge_base.organisation.public_id),
            "knowledge_base_id": str(source.knowledge_base.public_id),
            "source_id": str(source.public_id),
            "processing_version": job.processing_version,
            "display_title": source.display_title,
            "fetched_at": None,
            "document": None if document is None else {
                "id": str(document.public_id), "file_name": document.file_name,
                "mime_type": document.mime_type, "content_sha256": document.content_sha256,
            },
        }
        if source.source_type == KnowledgeSource.SourceType.WEBSITE:
            data["website"] = {
                "source_url": source.original_location,
                "allowed_domains": list(source.config.get("allowed_domains", [])),
                "domain_verified": source.domain_verified_at is not None,
            }
            pages = job.pages.exclude(processing_state__in=_PAGE_EXCLUDED_FROM_PAYLOAD)
            data["pages"] = InternalPageEntrySerializer(
                pages.order_by("created_at", "id"), many=True
            ).data
        return Response(data)


class InternalJobContentView(_InternalView):
    def get(self, request, public_id):
        self._verify(request)
        job = get_object_or_job_404(public_id)
        if job.document is None or not job.document.storage_key:
            raise NotFound("no document content for this job")
        return FileResponse(default_storage.open(job.document.storage_key, "rb"))


class InternalJobPageCreateView(_InternalView):
    """POST one crawled page for a website job (Option A, 7.02)."""

    def post(self, request, public_id):
        self._verify(request)
        job = get_object_or_job_404(public_id)
        serializer = InternalPageCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        page, created, duplicate = services.add_page(job=job, **serializer.validated_data)
        return Response(
            {"id": str(page.public_id), "duplicate": duplicate},
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class InternalJobPageContentView(_InternalView):
    """GET the stored text of one page. A page of another job is not found."""

    def get(self, request, public_id, document_id):
        self._verify(request)
        job = get_object_or_job_404(public_id)
        page = get_object_or_404(KnowledgeDocument, public_id=document_id, crawl_job=job)
        if not page.storage_key:
            raise NotFound("no content for this page")
        return FileResponse(
            default_storage.open(page.storage_key, "rb"),
            content_type="text/plain; charset=utf-8",
        )


class InternalJobStatusView(_InternalView):
    def patch(self, request, public_id):
        self._verify(request)
        job = get_object_or_job_404(public_id)
        serializer = InternalJobStatusSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.apply_job_status(job=job, **serializer.validated_data)
        return Response(status=status.HTTP_204_NO_CONTENT)


class InternalActiveSourcesView(_InternalView):
    """Signed GET for the AI nightly reconciler (reviewed §6.5): the sources whose
    chunks the AI vector store should still hold, with the current succeeded
    processing_version, scoped to one organisation. The reconciler deletes any
    embedding whose (source_id, version) is not in this set."""

    def get(self, request, public_id):
        self._verify(request)
        organisation_model = apps.get_model("organisations", "Organisation")
        organisation = get_object_or_404(organisation_model, public_id=public_id)
        sources = list(
            KnowledgeSource.objects.filter(
                organisation=organisation, status=KnowledgeSource.Status.ACTIVE,
            ).select_related("knowledge_base")
        )
        succeeded = dict(
            KnowledgeIngestionJob.objects.filter(
                organisation=organisation, source__in=sources,
                embedding_status=KnowledgeIngestionJob.StageStatus.SUCCEEDED,
            ).values_list("source_id").annotate(mx=Max("processing_version"))
        )
        return Response({
            "organisation_id": str(organisation.public_id),
            "sources": [
                {
                    "source_id": str(s.public_id),
                    "embedding_model_key": s.knowledge_base.embedding_model_key,
                    "current_version": succeeded.get(s.id),
                }
                for s in sources
            ],
        })


def get_object_or_job_404(public_id):
    """Resolve a job by public_id with NO tenant scoping: the signature is the
    trust boundary for internal calls, and updates are scoped to the job's own
    organisation inside the service."""
    return get_object_or_404(
        KnowledgeIngestionJob.objects.select_related(
            "source", "source__knowledge_base", "source__knowledge_base__organisation",
            "document"),
        public_id=public_id,
    )
```

### 4.6 `backend/app/knowledge/urls.py`

```python
"""Knowledge API routes (Task 5.06, 7.02). Mounted under api/v1/ in app_settings/urls.py."""

from django.urls import path
from rest_framework.routers import SimpleRouter

from knowledge.views import (
    DocumentUploadView,
    InternalActiveSourcesView,
    InternalJobContentView,
    InternalJobPageContentView,
    InternalJobPageCreateView,
    InternalJobPayloadView,
    InternalJobStatusView,
    KnowledgeBaseViewSet,
    SourceDestroyView,
    SourceListCreateView,
    SourceRefreshView,
    SourceStatusView,
)

router = SimpleRouter()
router.register("knowledge/knowledge-bases", KnowledgeBaseViewSet, basename="knowledge-base")

urlpatterns = router.urls + [
    path("knowledge/knowledge-bases/<uuid:public_id>/sources/",
         SourceListCreateView.as_view(), name="knowledge-source-list"),
    path("knowledge/knowledge-bases/<uuid:public_id>/documents/",
         DocumentUploadView.as_view(), name="knowledge-document-upload"),
    path("knowledge/sources/<uuid:public_id>/refresh/",
         SourceRefreshView.as_view(), name="knowledge-source-refresh"),
    path("knowledge/sources/<uuid:public_id>/status/",
         SourceStatusView.as_view(), name="knowledge-source-status"),
    path("knowledge/sources/<uuid:public_id>/",
         SourceDestroyView.as_view(), name="knowledge-source-destroy"),
    path("knowledge/internal/jobs/<uuid:public_id>/payload/",
         InternalJobPayloadView.as_view(), name="knowledge-internal-payload"),
    path("knowledge/internal/jobs/<uuid:public_id>/content/",
         InternalJobContentView.as_view(), name="knowledge-internal-content"),
    path("knowledge/internal/jobs/<uuid:public_id>/pages/",
         InternalJobPageCreateView.as_view(), name="knowledge-internal-pages"),
    path("knowledge/internal/jobs/<uuid:public_id>/pages/<uuid:document_id>/content/",
         InternalJobPageContentView.as_view(), name="knowledge-internal-page-content"),
    path("knowledge/internal/jobs/<uuid:public_id>/status/",
         InternalJobStatusView.as_view(), name="knowledge-internal-status"),
    path("knowledge/internal/organisations/<uuid:public_id>/active-sources/",
         InternalActiveSourcesView.as_view(), name="knowledge-internal-active-sources"),
]
```

## 5. Migration, database and rollback

- **Schema change:** three nullable or defaulted columns (`source_url`, `fetched_at`, `crawl_job_id`), and four constraints changed or added. The existing `kdoc_org_src_sha_active_unique` is replaced (D4).
- **Data impact:** none in production. No website page rows exist before this change.
- **Forward:** apply `0003_website_pages` after owner approval. The assistant does not generate or apply it (CLAUDE.md section 4 item 10).
- **Rollback:** reverse the operations. Reinstating the old `kdoc_org_src_sha_active_unique` fails if two pages share a source and content hash. Delete the page rows first (`crawl_job_id IS NOT NULL`), then roll back.

## 6. Security impact

- Every new route is signed (`_InternalView._verify`) before any database read. Unsigned requests are refused with 403 (test `test_unsigned_page_post_is_rejected_and_stores_nothing`).
- Page writes are scoped to the job's own organisation. The model refuses a page whose organisation differs from its job's (`test_page_must_belong_to_the_same_organisation_as_its_crawl_job`).
- The content route refuses a page of another job with 404 (`test_content_endpoint_refuses_a_page_that_belongs_to_another_job`).
- The hash is checked server-side, not trusted from the caller (400 on mismatch).
- Text is capped at 512 KiB (400 on overflow), limiting storage and request size.
- Page URLs are checked to be http(s) in the serializer. Host allowlisting and SSRF checks happen on the AI side before the page is posted (7.02 Slice B.1).
- Page text is stored in the object store, not in the database, and is never logged.
- The payload exposes `allowed_domains` and `domain_verified` to the AI worker only, over a signed route.

## 7. Test mapping (`backend/app/knowledge/tests/test_website_pages.py`)

| Test | Behaviour | Expected before wiring | Expected after wiring |
|---|---|---|---|
| `test_unsigned_page_post_is_rejected_and_stores_nothing` | Unsigned POST refused, nothing stored | FAIL (404) | PASS (403) |
| `test_page_post_creates_one_pending_document_linked_to_the_job` | 201, PENDING, fields set | FAIL (404) | PASS |
| `test_same_url_and_same_content_is_idempotent_on_retry` | Retry returns 200, one row | FAIL (404) | PASS |
| `test_same_url_with_different_content_is_a_conflict` | 409, one row | FAIL (404) | PASS |
| `test_hash_that_does_not_match_the_text_is_rejected` | 400, nothing stored | FAIL (404) | PASS |
| `test_page_over_the_text_cap_is_rejected` | 400 over 512 KiB | FAIL (404) | PASS |
| `test_identical_text_on_another_page_is_reported_as_a_duplicate_not_stored_twice` | 200 duplicate true | FAIL (404) | PASS |
| `test_document_job_refuses_page_posts` | 409 for document job | FAIL (404) | PASS |
| `test_completed_job_refuses_page_posts` | 409 for completed job | FAIL (404) | PASS |
| `test_content_endpoint_returns_the_page_text_for_its_own_job` | Stream page text | FAIL (404) | PASS |
| `test_content_endpoint_refuses_a_page_that_belongs_to_another_job` | 404 across jobs | FAIL (content-type) | PASS |
| `test_payload_of_a_website_job_carries_the_website_block_and_its_pages` | payload `website` + `pages` | FAIL | PASS |
| `test_payload_of_a_document_job_has_no_website_block_or_pages` | document payload unchanged | PASS (guard) | PASS |
| `test_status_update_records_pages_failed` | `pages_failed` stored | FAIL (0 != 1) | PASS |
| `test_successful_website_job_publishes_its_pages_and_supersedes_older_pages` | AVAILABLE, older SUPERSEDED | FAIL (TypeError) | PASS |
| `test_failed_website_job_marks_its_pages_failed` | pages FAILED | FAIL (TypeError) | PASS |
| `test_refresh_of_an_unverified_website_source_is_refused` | 400 before cooldown | FAIL (no raise) | PASS |
| `test_refresh_of_a_verified_website_source_queues_a_job_without_a_document` | no document, version +1 | PASS (guard) | PASS |
| `test_page_must_belong_to_the_same_organisation_as_its_crawl_job` | model refuses cross-org page | FAIL (TypeError) | PASS |
| `test_database_refuses_two_pages_with_the_same_url_in_one_job` | DB unique (job, url) | FAIL (TypeError) | PASS |

Ran this turn, before any implementation (RED), `scripts/run-backend-tests.ps1 knowledge/tests/test_website_pages.py -v`: 18 failed, 2 passed (the two guards above). Two test defects were found and fixed in the RED file before this proposal: the refresh tests were blocked by the cooldown, which the fixture's own job triggered (now overridden as in `test_refresh.py`), and one assertion expected version 1 where the correct value is the source's version plus one.

Coverage: the 80% gate applies to the full backend suite, not this file alone. A file-only run reports 65% and is not a gate failure.

## 8. Notes for the owner

- `services.add_page` stores the object before commit (same pattern as `upload_document`). An orphaned object is possible if the transaction rolls back. It is harmless (no row points at it) and can be cleaned by the existing storage tooling later.
- `fetched_at` must be a timezone-aware value. The serializer's `DateTimeField` returns aware datetimes when `USE_TZ` is on (it is the project default).
- The internal routes keep plain JSON (D8). If the owner decides on the `ok` / `message` / `results` envelope later, it applies to the front-end API, not these routes.

APPROVED — OWNER TO INCORPORATE. Assistant reruns the tests after incorporation and reports the actual results.
