# Task 7.02b: Domain ownership verification for website sources (proposal)

Status: APPROVED by the project owner (2026-12-10), including the V8 deviation and the V7 residual risk. The owner incorporates the code; the assistant does not implement it. The migration (section 5.2) is approved as a proposal only and must be generated and checked by the owner (`makemigrations --check`). Nothing in `backend/` or `ai/src/` has been changed by the assistant.
Branch: `phase-07`. Closes the domain-verification half of the open 7.02 gate. The legal review is separate and is not covered here.
Pairs with: `task-7.02-wiring-django-proposal.md` and `task-7.02-wiring-ai-proposal.md` (approved and incorporated).

Process note: RED tests are now written and run (CLAUDE.md section 4, step 4). Backend `backend/app/knowledge/tests/test_domain_verification.py`: 24 tests, 24 failed, 0 passed (the failures are 404 on the new routes, `LookupError` for the missing model, and `ModuleNotFoundError` for `knowledge.verification` / `knowledge.domain_check_client`). AI `ai/tests/unit/test_domain_check.py`: 19 tests, 0 passed (12 failed, 7 errors, all `ModuleNotFoundError: src.modules.knowledge.verification`). Command: `scripts/run-backend-tests.ps1 knowledge/tests/test_domain_verification.py -v` and `scripts/run-ai-tests.ps1 tests/unit/test_domain_check.py --no-cov -v`.

Owner instruction: "for decisions do the best you recommend". Every decision V1–V10 is adopted at its recommended default. V8 (new modules) is therefore adopted as a deviation from the one-views-file pattern.

Gap tests added (RED, run in `phase-07-open-items-proposal.md` section 1): appended to `backend/app/knowledge/tests/test_domain_verification.py` and `ai/tests/unit/test_domain_check.py`, plus the new `backend/app/knowledge/tests/test_domain_check_client.py`. Results: backend 40 failed of 40; AI domain file 16 failed and 7 errors, including the 1024/1025-byte boundary, the invalid-hostname and timeout tests. The Phase 7 items are in `phase-07-open-items-proposal.md`.

## 1. Problem

A website source is refreshed only when `KnowledgeSource.domain_verified_at` is set (refresh gate in `services.refresh_source`). Nothing sets it yet. The AI worker's crawl already refuses an unverified domain (`domain_unverified`). This proposal adds the way an organisation proves it controls each domain it asks us to crawl, and the way that proof is recorded.

## 2. Sources consulted (CLAUDE.md section 8a)

| Source | What it says | How this proposal uses it |
|---|---|---|
| `amos-remote` `list_doc_sources` | Packs: AmosDrf, AmosFastapi, AmosFrontend, AmosLanggraph, AmosMobile, AmosMui, AmosProduction, AmosTerraform. | AmosDrf (backend) and AmosFastapi (AI service) are the matching packs. |
| AmosDrf `amos-drf-model-patterns.md` (read in an earlier turn of this task) | Models with UUID public ids and model helper methods. | Followed: `public_id` UUID, tenant consistency checks in the model, constraints in `Meta`. |
| AmosDrf `amos-drf-service-pattern.md` (read in an earlier turn) | Logic in services; a class with one `run()`. | Not adopted: the project's approved functional services are kept (same as 7.02). |
| AmosDrf `amos-drf-view-viewset.md` (read in an earlier turn) | Thin views; permissions declared on every view. | Followed: `IsAuthenticated` plus `require_permission` on every view. |
| AmosDrf `amos-drf-response-envelope.md` (read in an earlier turn) | `ok` / `message` / `results` for OneUp-style projects. | Not adopted, as decision D8 in the 7.02 Django proposal. Plain JSON, as the rest of this app. |
| AmosFastapi `amos-fastapi-async-db.md` (read earlier in this task) | Session lifetime is explicit; long external work goes out of the request. | The domain fetch runs in the AI service, never inside a Django transaction. Django holds no row lock while the network call runs (section 4). |
| AmosFastapi `amos-fastapi-api-auth-contract.md` (read earlier in this task) | Pydantic validation at the boundary; declare auth on every route. | Pydantic request and response models on the new route. The route is signed and checked before parsing. |
| AmosFastapi `amos-fastapi-testing.md` (read earlier in this task) | Fakes for external services; each red test fails for the right reason. | Section 7 test plan. The fetcher is faked, no network. |
| Project `CLAUDE.md` sections 2, 4, 5a, 6, 9 | Process, reuse, security, no new dependencies without approval. | No new dependency (stdlib `urllib` in Django, existing `PinnedFetcher` in the AI service). Shared signing and body verification extracted, not copied (5a). |
| Existing code read or grep-checked this turn (grep confirmed: `PinnedFetcher.get(url, *, allowed_domains, accept, max_bytes)`, `validate_allowlist`, the `UnsafeUrlError` / `DnsResolutionError` / `PageSkipped` / `TerminalIngestionError` hierarchy, `verify_internal_signature`, `NonceStore`, `context_max_age_seconds`, `internal_token`, `max_request_body_bytes`, `ingest_per_request_timeout_s`, `DomainConflictError` / `DomainValidationError` in `core/exceptions.py`, `require_permission`, `TENANT_WRITE_THROTTLES`, `request.membership`, `_audit` positional signature in `knowledge/services.py`, `_tenant_source` in `knowledge/views.py`, `AI_SERVICE_BASE_URL` and `KNOWLEDGE_NONCE_REDIS_URL` in `base.py`) | `backend/app/knowledge/internal_auth.py`, `ai/src/modules/execution_context/dependencies.py`, `ai/src/modules/knowledge/ingestion/crawl.py` (`FetchOutcome`, `_read_response`), `ai/src/interfaces/api/v1/router.py`, `backend/app/core/tenancy.py`, `backend/app/knowledge/migrations/0001_initial.py` | Base for the full files below. |
| Context7 | Not queried this turn. | No library API is new: Django and the existing `httpx` via `PinnedFetcher` are unchanged. The stdlib `urllib` calls are standard library. Flagged, not claimed. |

## 3. Decisions (owner to confirm; recommended default first)

| # | Decision | Recommended | Alternative and cost |
|---|---|---|---|
| V1 | Proof method | **HTTPS file at `https://<domain>/.well-known/sharppace-verify.txt` containing the token.** | DNS TXT record: needs `dnspython`, a new dependency that is not in the approved stack (CLAUDE.md section 9). |
| V2 | Where the fetch runs | **AI service, through a signed internal route**, reusing `PinnedFetcher` (allowlist, private-address block, redirect re-validation). | Django fetches directly: duplicates the SSRF guard, which section 5a forbids. |
| V3 | Scope | **Each allowed domain is verified separately.** Source is verified when every allowed domain is verified. | Apex-only with a public suffix list: needs a new dependency. |
| V4 | Permissions | **`knowledge.ingest` for start and check; `knowledge.view` for status.** No catalogue change. | A new `knowledge.verify_domain` permission: needs a permission migration and seed update. |
| V5 | Token and limits | **Token valid 7 days. At most 10 checks per challenge. Restarting a challenge issues a new token and resets the count.** | Longer or no expiry: weaker. |
| V6 | Fetch limits | **Body capped at 1 KiB. Timeout is `ingest_per_request_timeout_s`. Redirects only within the verified domain.** | Larger cap: no benefit, the token is short. |
| V7 | Expiry after verification | **Verification does not expire in the MVP. No scheduled re-check.** Residual risk: a domain can change hands later. | Periodic re-verification: needs a scheduler, which the MVP excludes (ingestion is manual). Flagged for the owner. |
| V8 | Where the new views live | **New module `knowledge/views_verification.py`.** It leaves `views.py` untouched. | Adding to `views.py` means re-emitting a 300-line file that is already incorporated. Deviation from one-views-file, approved by the owner if V8 is accepted. |
| V9 | Frontend UX | **Separate plan, not in this proposal.** The frontend plan must start with the AmosFrontend, AmosMui and `mui-mcp` source check (CLAUDE.md section 8a). | Include the UI here: would be an unchecked frontend plan. |
| V10 | Settings | **Add `AI_SERVICE_BASE_URL` (if not already present) and `KNOWLEDGE_DOMAIN_CHECK_TIMEOUT_S` (default 15).** | `backend/app/app_settings/settings/base.py` already defines `AI_SERVICE_BASE_URL` (default `http://ai:8001`, grep-confirmed). Only `KNOWLEDGE_DOMAIN_CHECK_TIMEOUT_S` is new. |

## 4. Behaviour

Start (`POST .../verifications/` with `{domain}`):
1. Source must be an active website source. The domain must be in `config.allowed_domains`.
2. A row for (source, domain) is created or reused. If not yet verified, a new token is issued and attempts reset.
3. Returns the instructions: the URL to create, the token, and the expiry.

Check (`POST .../verifications/check/` with `{domain}`):
1. **Transaction 1 (short):** lock the source and the row. Refuse if the row was never started, is expired, or has used all 10 checks. Otherwise count the attempt, and read the token.
2. **Network call, outside any transaction:** Django asks the AI service to fetch the file and compare it. Django holds no lock during the fetch.
3. **Transaction 2:** lock again. If the token changed while the fetch ran (the owner restarted), discard the result and ask the owner to check again. Otherwise record the reason. On success, mark the row verified, clear the token, and if every allowed domain is now verified set `source.domain_verified_at`.
4. If the AI service is unreachable, the check is refused with a retryable message. The attempt still counts (it was reserved in step 1).

Reason codes returned to Django: `ok`, `mismatch`, `not_found`, `too_large`, `unsafe`, `not_resolvable`, `unreachable`. No response body is echoed back, so the AI service cannot be used to read arbitrary hosts' content.

## 5. Files (full, flat)

### 5.1 Backend: `backend/app/knowledge/models.py`

```python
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

### 5.2 Backend migration: `backend/app/knowledge/migrations/0004_domain_verification.py` (NOT generated; for review)

```python
"""Task 7.02b: per-domain ownership challenges for website sources.

Schema change proposed for owner review (CLAUDE.md section 4 item 10).
Rollback: drop the table (section 6).
"""

import uuid

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("organisations", "0004_organisationownership"),
        ("knowledge", "0003_website_pages"),
    ]

    operations = [
        migrations.CreateModel(
            name="KnowledgeDomainVerification",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("public_id", models.UUIDField(default=uuid.uuid4, editable=False, unique=True)),
                ("domain", models.CharField(max_length=253)),
                ("token", models.CharField(blank=True, default="", max_length=64)),
                ("expires_at", models.DateTimeField(blank=True, null=True)),
                ("attempts", models.PositiveSmallIntegerField(default=0)),
                ("last_checked_at", models.DateTimeField(blank=True, null=True)),
                ("last_reason", models.CharField(blank=True, default="", max_length=32)),
                ("verified_at", models.DateTimeField(blank=True, null=True)),
                (
                    "organisation",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="knowledge_knowledgedomainverification_set",
                        to="organisations.organisation",
                    ),
                ),
                (
                    "source",
                    models.ForeignKey(
                        db_constraint=False,
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="domain_verifications",
                        to="knowledge.knowledgesource",
                    ),
                ),
            ],
            options={"ordering": ["domain"]},
        ),
        migrations.AddConstraint(
            model_name="knowledgedomainverification",
            constraint=models.UniqueConstraint(
                fields=("organisation", "source", "domain"),
                name="kdomver_src_domain_unique",
            ),
        ),
        migrations.AddConstraint(
            model_name="knowledgedomainverification",
            constraint=models.CheckConstraint(
                condition=models.Q(attempts__lte=10),
                name="kdomver_attempts_capped",
            ),
        ),
        migrations.AddConstraint(
            model_name="knowledgedomainverification",
            constraint=models.CheckConstraint(
                condition=~models.Q(domain=""),
                name="kdomver_domain_present",
            ),
        ),
    ]
```

Note: the `CreateModel` field list is written from the model and the `0001_initial.py` pattern. `makemigrations --check` must show no differences before incorporation. If it does, the migration is corrected to match the model, not the other way round.

### 5.3 Backend: `backend/app/knowledge/internal_auth.py` (full; signing added, verification refactored to use it)

```python
"""Signing and verification of the signed internal requests (Option A, Task 7.02b).

Same canonical string as Phase 6 (ai/src/infrastructure/internal_auth.py):
    f"{METHOD}.{path}.{timestamp}.{nonce}.{sha256(body)}"
HMAC-SHA256 with AI_INTERNAL_TOKEN. Verification (AI → Django) uses Redis
SET NX EX for replay protection. Signing (Django → AI) produces the same
signature the AI service verifies.
"""

from __future__ import annotations

import hashlib
import hmac
import time

import redis
from django.conf import settings

TIMESTAMP_HEADER = "HTTP_X_SHARPPACE_TIMESTAMP"
NONCE_HEADER = "HTTP_X_SHARPPACE_NONCE"
SIGNATURE_HEADER = "HTTP_X_SHARPPACE_SIGNATURE"

# Header names as sent on the wire (Django → AI).
OUTBOUND_TIMESTAMP_HEADER = "X-SharpPace-Timestamp"
OUTBOUND_NONCE_HEADER = "X-SharpPace-Nonce"
OUTBOUND_SIGNATURE_HEADER = "X-SharpPace-Signature"


class InternalAuthError(Exception):
    pass


_redis_client: redis.Redis | None = None


def _nonce_client() -> redis.Redis:
    global _redis_client
    if _redis_client is None:
        _redis_client = redis.Redis.from_url(settings.KNOWLEDGE_NONCE_REDIS_URL)
    return _redis_client


def sign_request(*, token: str, method: str, path: str, timestamp: int, nonce: str, body: bytes) -> str:
    """Signature for one internal request. The single Django-side definition of the canonical string."""
    digest = hashlib.sha256(body).hexdigest()
    canonical = f"{method.upper()}.{path}.{timestamp}.{nonce}.{digest}".encode()
    return hmac.new(token.encode(), canonical, hashlib.sha256).hexdigest()


def verify_internal_request(*, method: str, path: str, headers, body: bytes) -> None:
    token = settings.AI_INTERNAL_TOKEN
    if not token:
        raise InternalAuthError("internal token not configured")
    try:
        ts = int(headers.get(TIMESTAMP_HEADER, ""))
    except (TypeError, ValueError) as exc:
        raise InternalAuthError("bad timestamp") from exc
    nonce = headers.get(NONCE_HEADER, "")
    signature = headers.get(SIGNATURE_HEADER, "")
    if not nonce or not signature:
        raise InternalAuthError("missing signature headers")
    now = int(time.time())
    max_age = settings.KNOWLEDGE_INTERNAL_MAX_AGE_SECONDS
    if now - ts > max_age or ts - now > 5:
        raise InternalAuthError("stale request")
    expected = sign_request(
        token=token, method=method, path=path, timestamp=ts, nonce=nonce, body=body
    )
    if not hmac.compare_digest(expected.encode(), signature.strip().lower().encode()):
        raise InternalAuthError("signature mismatch")
    ttl = max_age + 5
    if not _nonce_client().set(f"djnonce:{nonce}", "1", ex=ttl, nx=True):
        raise InternalAuthError("nonce replay")
```

### 5.4 Backend: `backend/app/knowledge/domain_check_client.py` (new)

Why a new file: it is the only place Django calls the AI service. Stdlib `urllib`, so no dependency is added (V1).

```python
"""Django → AI client for one domain-ownership check (Task 7.02b).

Stdlib only (no new dependency). The request is signed with the same canonical
string the AI service verifies. Redirects are refused: the check is one POST to
the AI service's own URL, and a redirect would send the signed request elsewhere.
"""

from __future__ import annotations

import json
import secrets
import time
import urllib.error
import urllib.request
from dataclasses import dataclass

from django.conf import settings

from knowledge.internal_auth import (
    OUTBOUND_NONCE_HEADER,
    OUTBOUND_SIGNATURE_HEADER,
    OUTBOUND_TIMESTAMP_HEADER,
    sign_request,
)

DOMAIN_CHECK_PATH = "/api/v1/knowledge/internal/domain-checks"
_MAX_RESPONSE_BYTES = 4096


class DomainCheckUnavailable(Exception):
    """The AI service did not give a usable answer. The caller may retry."""


@dataclass(frozen=True, slots=True)
class DomainCheckResult:
    verified: bool
    reason: str


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def request_domain_check(*, domain: str, token: str) -> DomainCheckResult:
    body = json.dumps(
        {"domain": domain, "token": token},
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    timestamp = int(time.time())
    nonce = secrets.token_hex(16)
    headers = {
        "Content-Type": "application/json",
        OUTBOUND_TIMESTAMP_HEADER: str(timestamp),
        OUTBOUND_NONCE_HEADER: nonce,
        OUTBOUND_SIGNATURE_HEADER: sign_request(
            token=settings.AI_INTERNAL_TOKEN,
            method="POST",
            path=DOMAIN_CHECK_PATH,
            timestamp=timestamp,
            nonce=nonce,
            body=body,
        ),
    }
    request = urllib.request.Request(
        settings.AI_SERVICE_BASE_URL.rstrip("/") + DOMAIN_CHECK_PATH,
        data=body,
        headers=headers,
        method="POST",
    )
    try:
        with _OPENER.open(request, timeout=settings.KNOWLEDGE_DOMAIN_CHECK_TIMEOUT_S) as response:
            raw = response.read(_MAX_RESPONSE_BYTES + 1)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise DomainCheckUnavailable("the AI service did not answer") from exc
    if len(raw) > _MAX_RESPONSE_BYTES:
        raise DomainCheckUnavailable("the AI service answer is too large")
    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise DomainCheckUnavailable("the AI service answer is not JSON") from exc
    if not isinstance(data, dict) or not isinstance(data.get("verified"), bool):
        raise DomainCheckUnavailable("the AI service answer is malformed")
    return DomainCheckResult(
        verified=data["verified"],
        reason=str(data.get("reason", ""))[:32],
    )
```

### 5.5 Backend: `backend/app/knowledge/verification.py` (new service module)

Why a new module and not `services.py`: `services.py` is about 520 lines already and this is a separate rule set (V8 applies to views). It reuses `_audit` from `services.py`. Importing a private helper across modules is a known smell. The follow-up is to make `_audit` public (section 8).

```python
"""Domain ownership verification for website sources (Task 7.02b).

An organisation proves it controls each allowed domain by serving a token file
at https://<domain>/.well-known/sharppace-verify.txt. The AI service fetches it
(SSRF guard). The network call runs with no database transaction open.
"""

from __future__ import annotations

import re
import secrets
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from core.exceptions import DomainConflictError, DomainValidationError
from knowledge.domain_check_client import DomainCheckUnavailable, request_domain_check
from knowledge.models import KnowledgeDomainVerification, KnowledgeSource
from knowledge.services import _audit

TOKEN_TTL = timedelta(days=7)
MAX_CHECKS = 10
VERIFY_PATH = "/.well-known/sharppace-verify.txt"
_HOSTNAME = re.compile(r"^(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")


def normalise_domain(domain: str) -> str:
    value = (domain or "").strip().lower().rstrip(".")
    if not _HOSTNAME.match(value):
        raise DomainValidationError("Enter a valid domain name, such as shop.example.com.")
    return value


def verification_url(domain: str) -> str:
    return f"https://{domain}{VERIFY_PATH}"


def _require_website_source(source) -> None:
    if source.source_type != KnowledgeSource.SourceType.WEBSITE:
        raise DomainValidationError("Domain verification applies to website sources only.")
    if source.status != KnowledgeSource.Status.ACTIVE:
        raise DomainValidationError("Cannot verify a domain on an archived source.")


def _allowed_domains(source) -> list[str]:
    return [normalise_domain(d) for d in (source.config or {}).get("allowed_domains", [])]


def _require_allowed(source, domain: str) -> None:
    if domain not in _allowed_domains(source):
        raise DomainValidationError("That domain is not in this source's allowed domains.")


@transaction.atomic
def start_domain_verification(*, source, domain, actor=None, actor_membership=None):
    """Issue (or reissue) the token for one allowed domain. Returns the challenge row."""
    locked = KnowledgeSource.objects.select_for_update().get(pk=source.pk)
    _require_website_source(locked)
    domain = normalise_domain(domain)
    _require_allowed(locked, domain)
    row, _ = KnowledgeDomainVerification.objects.get_or_create(
        organisation_id=locked.organisation_id,
        source=locked,
        domain=domain,
    )
    row = KnowledgeDomainVerification.objects.select_for_update().get(pk=row.pk)
    if row.verified_at is None:
        row.token = secrets.token_urlsafe(32)
        row.expires_at = timezone.now() + TOKEN_TTL
        row.attempts = 0
        row.last_reason = ""
        row.save(update_fields=["token", "expires_at", "attempts", "last_reason", "updated_at"])
        _audit(
            locked.organisation_id,
            "knowledge.domain.verification_started",
            "knowledge_source",
            locked.public_id,
            actor,
            actor_membership,
            {"domain": domain},
        )
    return row


def _reserve_attempt(source, domain: str) -> str:
    """Transaction 1: count one check and return the token to present. No network."""
    with transaction.atomic():
        locked = KnowledgeSource.objects.select_for_update().get(pk=source.pk)
        _require_website_source(locked)
        _require_allowed(locked, domain)
        row = (
            KnowledgeDomainVerification.objects.select_for_update()
            .filter(source=locked, domain=domain)
            .first()
        )
        if row is None:
            raise DomainValidationError("Start the verification for this domain first.")
        if row.verified_at is not None:
            return ""
        now = timezone.now()
        if row.expires_at is None or row.expires_at < now:
            raise DomainValidationError("The verification token has expired; start again.")
        if row.attempts >= MAX_CHECKS:
            raise DomainConflictError("Too many checks for this domain; start verification again.")
        row.attempts += 1
        row.last_checked_at = now
        row.save(update_fields=["attempts", "last_checked_at", "updated_at"])
        return row.token


def check_domain_verification(*, source, domain, actor=None, actor_membership=None):
    """Check the token file for one domain. Returns the challenge row."""
    domain = normalise_domain(domain)
    token = _reserve_attempt(source, domain)
    if not token:
        return KnowledgeDomainVerification.objects.get(source=source, domain=domain)

    # No transaction and no row lock are held while the AI service fetches.
    try:
        result = request_domain_check(domain=domain, token=token)
    except DomainCheckUnavailable as exc:
        raise DomainConflictError(
            "The verification service is unavailable; try again shortly."
        ) from exc

    with transaction.atomic():
        locked = KnowledgeSource.objects.select_for_update().get(pk=source.pk)
        row = KnowledgeDomainVerification.objects.select_for_update().get(
            source=locked, domain=domain
        )
        if row.token != token:
            # The owner restarted the challenge while the fetch ran; this answer is stale.
            raise DomainConflictError("The verification was restarted; check again.")
        row.last_reason = result.reason
        if result.verified:
            row.verified_at = timezone.now()
            row.token = ""
            row.expires_at = None
            row.save(update_fields=[
                "last_reason", "verified_at", "token", "expires_at", "updated_at",
            ])
            _audit(
                locked.organisation_id,
                "knowledge.domain.verified",
                "knowledge_source",
                locked.public_id,
                actor,
                actor_membership,
                {"domain": domain},
            )
            _mark_source_if_all_verified(locked)
        else:
            row.save(update_fields=["last_reason", "updated_at"])
    return row


def _mark_source_if_all_verified(source) -> None:
    allowed = set(_allowed_domains(source))
    verified = set(
        source.domain_verifications.filter(verified_at__isnull=False).values_list("domain", flat=True)
    )
    if allowed and allowed <= verified and source.domain_verified_at is None:
        source.domain_verified_at = timezone.now()
        source.save(update_fields=["domain_verified_at", "updated_at"])


def list_domain_verifications(*, source):
    return KnowledgeDomainVerification.objects.filter(source=source).order_by("domain")
```

### 5.6 Backend: `backend/app/knowledge/serializers.py` (full; three serializers added at the end)

```python
"""Knowledge API serializers (Task 5.06, 7.02, 7.02b). Validate input and shape output only."""

from rest_framework import serializers

from knowledge.models import (
    KnowledgeBase,
    KnowledgeDocument,
    KnowledgeDomainVerification,
    KnowledgeIngestionJob,
    KnowledgeSource,
)
from knowledge.verification import verification_url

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


class DomainNameSerializer(serializers.Serializer):
    """Body of the start and check requests: one domain from the source's allowed list."""

    domain = serializers.CharField(max_length=253)


class DomainVerificationSerializer(serializers.ModelSerializer):
    """Status of one domain. The token is never included (it is shown once, on start)."""

    verified = serializers.SerializerMethodField()

    class Meta:
        model = KnowledgeDomainVerification
        fields = ["domain", "verified", "expires_at", "attempts", "last_checked_at",
                  "last_reason"]
        read_only_fields = fields

    def get_verified(self, obj):
        return obj.verified_at is not None


class DomainVerificationInstructionsSerializer(serializers.ModelSerializer):
    """Shown once, when a verification starts: where to publish the token, and the token."""

    url = serializers.SerializerMethodField()

    class Meta:
        model = KnowledgeDomainVerification
        fields = ["domain", "url", "token", "expires_at"]
        read_only_fields = fields

    def get_url(self, obj):
        return verification_url(obj.domain)
```

### 5.7 Backend: `backend/app/knowledge/views_verification.py` (new; see V8)

```python
"""Domain verification views for website sources (Task 7.02b). Thin: request → permission → service → serializer."""

from __future__ import annotations

from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.generics import GenericAPIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from core.permissions import require_permission
from core.throttles import TENANT_WRITE_THROTTLES
from knowledge import verification
from knowledge.serializers import (
    DomainNameSerializer,
    DomainVerificationInstructionsSerializer,
    DomainVerificationSerializer,
)
from knowledge.views import _tenant_source


class SourceDomainVerificationView(GenericAPIView):
    """GET: status of every domain. POST: start (or reissue) the token for one domain."""

    authentication_classes = [SessionAuthentication]
    throttle_classes = TENANT_WRITE_THROTTLES
    http_method_names = ["get", "post", "head", "options"]

    def get_permissions(self):
        key = "knowledge.view" if self.request.method == "GET" else "knowledge.ingest"
        return [IsAuthenticated(), require_permission(key)()]

    def get(self, request, public_id):
        source = _tenant_source(request, public_id)
        rows = verification.list_domain_verifications(source=source)
        return Response(DomainVerificationSerializer(rows, many=True).data)

    def post(self, request, public_id):
        source = _tenant_source(request, public_id)
        serializer = DomainNameSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        row = verification.start_domain_verification(
            source=source,
            domain=serializer.validated_data["domain"],
            actor=request.user,
            actor_membership=request.membership,
        )
        return Response(
            DomainVerificationInstructionsSerializer(row).data,
            status=status.HTTP_201_CREATED,
        )


class SourceDomainVerificationCheckView(GenericAPIView):
    """POST: check the token file for one domain. Answers 200 with the result either way."""

    authentication_classes = [SessionAuthentication]
    throttle_classes = TENANT_WRITE_THROTTLES
    permission_classes = [IsAuthenticated, require_permission("knowledge.ingest")]
    http_method_names = ["post", "head", "options"]

    def post(self, request, public_id):
        source = _tenant_source(request, public_id)
        serializer = DomainNameSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        row = verification.check_domain_verification(
            source=source,
            domain=serializer.validated_data["domain"],
            actor=request.user,
            actor_membership=request.membership,
        )
        return Response(DomainVerificationSerializer(row).data)
```

### 5.8 Backend: `backend/app/knowledge/urls.py` (full)

```python
"""Knowledge API routes (Task 5.06, 7.02, 7.02b). Mounted under api/v1/ in app_settings/urls.py."""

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
from knowledge.views_verification import (
    SourceDomainVerificationCheckView,
    SourceDomainVerificationView,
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
    path("knowledge/sources/<uuid:public_id>/verifications/",
         SourceDomainVerificationView.as_view(), name="knowledge-source-verifications"),
    path("knowledge/sources/<uuid:public_id>/verifications/check/",
         SourceDomainVerificationCheckView.as_view(), name="knowledge-source-verifications-check"),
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

### 5.9 AI: `ai/src/modules/common/signed_request.py` (new; shared by every signed route)

Why new: `execution_context/dependencies.py` already does the header, size, and signature checks. The new route needs the same checks. Copying them would violate section 5a, so they move here, and both routes call them.

```python
"""Verify a signed internal request and return its body (shared by signed routes).

Checks the three SharpPace headers, the body size cap, the HMAC signature, the
timestamp window and the nonce. Returns the raw body; each route parses it.
"""

from __future__ import annotations

import time

from starlette.requests import Request

from src.infrastructure.internal_auth import (
    ExpiredRequestError,
    InvalidSignatureError,
    NonceStore,
    ReplayedNonceError,
    verify_internal_signature,
)
from src.modules.common.exceptions import NotAuthenticatedError, PayloadTooLargeError

TIMESTAMP_HEADER = "X-SharpPace-Timestamp"
NONCE_HEADER = "X-SharpPace-Nonce"
SIGNATURE_HEADER = "X-SharpPace-Signature"


async def verify_signed_body(request: Request) -> bytes:
    settings = request.app.state.settings
    nonce_store: NonceStore | None = getattr(request.app.state, "nonce_store", None)

    timestamp_raw = request.headers.get(TIMESTAMP_HEADER)
    nonce = request.headers.get(NONCE_HEADER)
    signature = request.headers.get(SIGNATURE_HEADER)
    if not timestamp_raw or not nonce or not signature:
        raise NotAuthenticatedError("missing internal authentication headers")

    try:
        timestamp = int(timestamp_raw)
    except ValueError as exc:
        raise NotAuthenticatedError("invalid timestamp header") from exc

    body = await request.body()
    if len(body) > settings.max_request_body_bytes:
        raise PayloadTooLargeError("request body exceeds maximum allowed size")

    try:
        verify_internal_signature(
            token=settings.internal_token.get_secret_value(),
            method=request.method,
            path=request.url.path,
            timestamp=timestamp,
            nonce=nonce,
            body=body,
            signature=signature,
            max_age_seconds=settings.context_max_age_seconds,
            max_future_skew_seconds=settings.context_max_future_skew_seconds,
            now=int(time.time()),
            nonce_store=nonce_store,
        )
    except ExpiredRequestError as exc:
        raise NotAuthenticatedError("stale internal request") from exc
    except ReplayedNonceError as exc:
        raise NotAuthenticatedError("replayed internal request") from exc
    except InvalidSignatureError as exc:
        raise NotAuthenticatedError("invalid internal signature") from exc
    return body
```

### 5.10 AI: `ai/src/modules/execution_context/dependencies.py` (full; now calls the shared check; behaviour unchanged)

```python
"""FastAPI dependency that authenticates and parses the signed request body."""

from __future__ import annotations

import json

from pydantic import ValidationError
from starlette.requests import Request

from src.infrastructure.logging import correlation_id_var
from src.modules.common.exceptions import (
    PermissionDeniedError,
    ValidationFailedError,
)
from src.modules.common.signed_request import (
    NONCE_HEADER,
    SIGNATURE_HEADER,
    TIMESTAMP_HEADER,
    verify_signed_body,
)
from src.modules.execution_context.schemas import ExecuteRequest, ExecutionContext

REQUIRED_PERMISSION = "agents.execute"

__all__ = [
    "NONCE_HEADER",
    "REQUIRED_PERMISSION",
    "SIGNATURE_HEADER",
    "TIMESTAMP_HEADER",
    "SignedExecution",
    "require_signed_execution",
]


class SignedExecution:
    def __init__(self, context: ExecutionContext, input_message: str) -> None:
        self.context = context
        self.input_message = input_message


async def require_signed_execution(request: Request) -> SignedExecution:
    body = await verify_signed_body(request)

    try:
        data = json.loads(body or b"{}")
    except json.JSONDecodeError as exc:
        raise ValidationFailedError("request body is not valid JSON") from exc

    try:
        parsed = ExecuteRequest.model_validate(data)
    except ValidationError as exc:
        raise ValidationFailedError("invalid execution request") from exc

    # Django is the authority for permissions; the AI service refuses to run
    # a signed context that does not carry the execution permission (D-6).
    if REQUIRED_PERMISSION not in parsed.context.permission_context.permissions:
        raise PermissionDeniedError("agent execution permission is required")

    # Reconcile request-wide logging correlation_id with the signed context.
    correlation_id_var.set(parsed.context.correlation_id)
    return SignedExecution(context=parsed.context, input_message=parsed.input.message)
```

### 5.11 AI: `ai/src/modules/knowledge/verification/schemas.py` (new)

```python
"""Request and response models for the signed domain-check route (Task 7.02b)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Reason = Literal[
    "ok",
    "mismatch",
    "not_found",
    "too_large",
    "unsafe",
    "not_resolvable",
    "unreachable",
]


class DomainCheckRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    domain: str = Field(min_length=1, max_length=253)
    token: str = Field(min_length=32, max_length=64)


class DomainCheckResponse(BaseModel):
    verified: bool
    reason: Reason
```

### 5.12 AI: `ai/src/modules/knowledge/verification/checker.py` (new)

```python
"""Fetch one domain's token file and compare it (Task 7.02b).

Uses the crawl's PinnedFetcher, so the allowlist, the private-address block and
redirect re-validation apply. The domain is the only allowed host: a redirect
off it is refused. The response body is never returned; only a reason code is.
"""

from __future__ import annotations

import hmac

from src.modules.knowledge.ingestion.crawl import PageSkipped, PinnedFetcher
from src.modules.knowledge.ingestion.errors import (
    TerminalIngestionError,
    TransientIngestionError,
)
from src.modules.knowledge.ingestion.url_guard import (
    DnsResolutionError,
    UnsafeUrlError,
    validate_allowlist,
)
from src.modules.knowledge.verification.schemas import DomainCheckResponse

VERIFY_PATH = "/.well-known/sharppace-verify.txt"
MAX_TOKEN_FILE_BYTES = 1024


def _any_content_type(_content_type: str) -> bool:
    # The token is the proof, not the content type: a server may label a text file as anything.
    return True


async def check_domain_token(
    *, domain: str, token: str, fetcher: PinnedFetcher
) -> DomainCheckResponse:
    try:
        allowed = validate_allowlist([domain])
        outcome = await fetcher.get(
            f"https://{domain}{VERIFY_PATH}",
            allowed_domains=allowed,
            accept=_any_content_type,
            max_bytes=MAX_TOKEN_FILE_BYTES,
        )
    except UnsafeUrlError:
        return DomainCheckResponse(verified=False, reason="unsafe")
    except DnsResolutionError:
        return DomainCheckResponse(verified=False, reason="not_resolvable")
    except PageSkipped:
        return DomainCheckResponse(verified=False, reason="too_large")
    except (TransientIngestionError, TerminalIngestionError):
        return DomainCheckResponse(verified=False, reason="unreachable")

    if outcome.status_code != 200:
        return DomainCheckResponse(verified=False, reason="not_found")
    try:
        presented = outcome.body.decode("utf-8").strip()
    except UnicodeDecodeError:
        return DomainCheckResponse(verified=False, reason="mismatch")
    if hmac.compare_digest(presented.encode("utf-8"), token.encode("utf-8")):
        return DomainCheckResponse(verified=True, reason="ok")
    return DomainCheckResponse(verified=False, reason="mismatch")
```

Note: `UnsafeUrlError`, `DnsResolutionError` and `PageSkipped` are subclasses of `TerminalIngestionError`. The `except` order above is deliberate: the specific cases come first. Before incorporation, confirm that `validate_allowlist` raises `UnsafeUrlError` (not another class) for an invalid domain, by reading `url_guard.py`.

### 5.13 AI: `ai/src/modules/knowledge/verification/routes.py` (new)

```python
"""Signed internal route: Django asks the AI service to check one domain (Task 7.02b)."""

from __future__ import annotations

from fastapi import APIRouter, Request
from pydantic import ValidationError

from src.modules.common.exceptions import ValidationFailedError
from src.modules.common.signed_request import verify_signed_body
from src.modules.knowledge.ingestion.crawl import PinnedFetcher
from src.modules.knowledge.verification.checker import check_domain_token
from src.modules.knowledge.verification.schemas import DomainCheckRequest, DomainCheckResponse

router = APIRouter(prefix="/knowledge/internal", tags=["knowledge-internal"])


@router.post("/domain-checks", response_model=DomainCheckResponse)
async def check_domain(request: Request) -> DomainCheckResponse:
    body = await verify_signed_body(request)
    try:
        payload = DomainCheckRequest.model_validate_json(body or b"{}")
    except ValidationError as exc:
        raise ValidationFailedError("invalid domain check request") from exc
    fetcher = PinnedFetcher(timeout_s=request.app.state.settings.ingest_per_request_timeout_s)
    return await check_domain_token(
        domain=payload.domain, token=payload.token, fetcher=fetcher
    )
```

`ai/src/modules/knowledge/verification/__init__.py` is an empty file. Every other AI module package has one; confirm before incorporation.

### 5.14 AI: `ai/src/interfaces/api/v1/router.py` (full)

```python
"""Mount feature routers under /api/v1 (Task 6.01, 7.02b)."""

from __future__ import annotations

from fastapi import APIRouter

from src.modules.agent.routes import router as agent_router
from src.modules.knowledge.verification.routes import router as domain_check_router

api_v1_router = APIRouter(prefix="/api/v1")
api_v1_router.include_router(agent_router)
api_v1_router.include_router(domain_check_router)
```

## 6. Configuration

- `KNOWLEDGE_DOMAIN_CHECK_TIMEOUT_S = 15` in the Django settings (V10).
- `AI_SERVICE_BASE_URL`: already defined in `backend/app/app_settings/settings/base.py` (default `http://ai:8001`). No change. Production must set it explicitly in the environment; the default is for Docker Compose only.
- No new AI settings. `ingest_per_request_timeout_s` already exists.
- `.env.example` gets the new variable, if one is added.

## 7. Test plan (to be written RED and run before incorporation)

Backend, `backend/app/knowledge/tests/test_domain_verification.py`:

| Test | Behaviour | Expected before incorporation |
|---|---|---|
| start issues a token and returns the instructions | token set, URL built, expiry 7 days | FAIL (no module) |
| start refuses a domain not in allowed_domains | 400 | FAIL |
| start refuses a document or archived source | 400 | FAIL |
| start on a verified domain keeps the verification | no token change | FAIL |
| check refused before start | 400 | FAIL |
| check refused after expiry | 400, attempt not counted | FAIL |
| check counts attempts and refuses the 11th | 409 on the 11th | FAIL |
| check records verified and clears the token | `verified_at` set, `token` empty | FAIL |
| source is marked verified only when every allowed domain is | `domain_verified_at` set on the last one only | FAIL |
| a restart during the fetch discards the stale answer | 409, row keeps the new token | FAIL |
| AI unavailable → 409 and the attempt still counts | attempts +1 | FAIL |
| GET status never includes the token | token absent from response | FAIL |
| tenant isolation: another org's source gives 404 | cross-tenant | FAIL |
| permission: viewer may GET, not POST | 403 on POST | FAIL |
| model: row must belong to the source's organisation | ValidationError | FAIL |
| DB: attempts > 10 rejected | IntegrityError | FAIL |

The network client is replaced with a fake in the service tests. No test calls the real AI service.

AI, `ai/tests/unit/test_domain_check.py`:

| Test | Behaviour | Expected before incorporation |
|---|---|---|
| token file equal to the token → verified, reason ok | | FAIL (no module) |
| token file with a different value → mismatch | | FAIL |
| 404 → not_found | | FAIL |
| body over 1 KiB → too_large | | FAIL |
| private address → unsafe | | FAIL |
| DNS failure → not_resolvable | | FAIL |
| transient failure → unreachable | | FAIL |
| redirect off the domain → unsafe | | FAIL |
| non-UTF-8 body → mismatch | | FAIL |
| route: unsigned request refused | 403 or 401 as the existing routes do | FAIL |
| route: signed request returns the check result | | FAIL |
| execution route unchanged after the refactor | existing `test_execution*` suite stays green | PASS (guard) |

The fetcher is faked with `httpx.MockTransport` and a fake resolver. No network.

Also before incorporation: `makemigrations --check` must report no changes for the knowledge app.

## 8. Security impact

- The token is public by design. It is useful only to someone who can publish the file on the domain. That is the proof.
- SSRF: the fetch runs only in the AI service, through `PinnedFetcher`. Domains that resolve to private or internal addresses are refused. Redirects leaving the domain are refused.
- The response body is never returned to Django or the browser. Only a reason code is.
- Django holds no row lock during the fetch, so a slow or hostile site cannot block other requests for the same source.
- Attempts are capped at 10 per challenge and the source is rate limited by the tenant write throttles.
- The AI route is signed and checked before parsing. The body size cap applies first.
- Tenant isolation: every lookup goes through the source, which is scoped to the organisation. Cross-tenant access returns 404.
- The check does not run on documents or manual sources.
- Residual risk (V7): verification does not expire. A domain that changes owner keeps its verified status until a source is changed or removed.

## 9. Database impact and rollback

- One new table, `knowledge_knowledgedomainverification`. No existing table changes. No data is migrated.
- Rollback: drop the table. Verified sources keep `domain_verified_at` set, which is harmless because the table is only needed to create new verifications. To return to the pre-7.02b state, also clear `domain_verified_at` on website sources. This is a data change and needs its own approval.

## 10. Open items for the owner

1. Confirm V1–V10.
2. Confirm that production sets `AI_SERVICE_BASE_URL` explicitly (the existing default is the Compose hostname).
0. RED tests are written and run (see the process note at the top). Before incorporation, the owner should re-run them after the code is incorporated and report actual results.
3. Approve the new modules (V8 `views_verification.py`, and the `verification.py` service module). They avoid rewriting two large incorporated files.
4. Follow-ups, not blocking: make `services._audit` public (it is imported privately by `verification.py`); move `views._tenant_source` to `core.tenancy` (it is imported privately by `views_verification.py`).
5. Frontend UX (V9) is a separate plan. It must start with the AmosFrontend, AmosMui and `mui-mcp` source check.
6. The legal review gate is separate and still open. This proposal does not clear it.

AWAITING PROJECT-OWNER APPROVAL — DO NOT IMPLEMENT DIRECTLY IN IDE.
