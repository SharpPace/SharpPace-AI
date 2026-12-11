"""Knowledge-domain metadata models (Tasks 4.04–4.07, 7.02, 7.02b)."""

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
            CheckConstraint(condition=Q(status__in=["active", "archived"]), name="kb_status_valid"),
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


class KnowledgeDomainVerification(TenantOwnedModel):
    """One domain's ownership challenge for a website source (Task 7.02b).

    The token is public by design (it is served in a file on the domain), so it
    is stored as issued. It is cleared once the domain is verified.
    """

    public_id = models.UUIDField(unique=True, default=uuid.uuid4, editable=False)
    source = models.ForeignKey(
        "knowledge.KnowledgeSource",
        on_delete=models.CASCADE,
        related_name="domain_verifications",
        db_constraint=False,
    )
    domain = models.CharField(max_length=253)
    token = models.CharField(max_length=64, blank=True, default="")
    expires_at = models.DateTimeField(null=True, blank=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    last_checked_at = models.DateTimeField(null=True, blank=True)
    last_reason = models.CharField(max_length=32, blank=True, default="")
    verified_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["domain"]
        constraints = [
            UniqueConstraint(
                fields=["organisation", "source", "domain"],
                name="kdomver_src_domain_unique",
            ),
            CheckConstraint(condition=Q(attempts__lte=10), name="kdomver_attempts_capped"),
            CheckConstraint(condition=~Q(domain=""), name="kdomver_domain_present"),
        ]

    def _validate_tenant_consistency(self):
        if self.source_id is not None and self.source.organisation_id != self.organisation_id:
            raise ValidationError(
                "A domain verification must belong to the same organisation as its source."
            )

    def clean(self):
        super().clean()
        self._validate_tenant_consistency()

    def save(self, *args, **kwargs):
        self._validate_tenant_consistency()
        super().save(*args, **kwargs)

    def __str__(self):
        return self.domain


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
            CheckConstraint(condition=Q(processing_version__gte=1), name="kjob_version_gte_1"),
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
                raise ValidationError(
                    "Ingestion job document must belong to the same organisation."
                )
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
