"""Task 7.02 wiring, Django side (Option A): one KnowledgeDocument per crawled page (RED).

Written before the code exists (CLAUDE.md section 4, step 4). Black-box over the
signed internal routes and the services. Red until the owner incorporates
docs/engineering/proposals/task-7.02-wiring-django-proposal.md: the page routes,
the crawl_job / source_url / fetched_at fields, the website payload block, the
pages_failed status field and the website branches do not exist yet, so these
fail with 404, AttributeError or TypeError.

Signature-valid cases need Redis for the nonce store (as test_internal_callback.py
does) and are skipped without it. Services-only cases need no Redis.
"""

import hashlib
import json

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from core.exceptions import DomainValidationError
from knowledge import services
from knowledge.models import (
    KnowledgeBase,
    KnowledgeDocument,
    KnowledgeIngestionJob,
    KnowledgeSource,
)
from knowledge.tests.helpers import (
    INTERNAL_MAX_AGE,
    INTERNAL_TOKEN,
    NONCE_REDIS_URL,
    make_org,
    needs_redis,
    sign_internal,
)

INTERNAL_OVERRIDES = override_settings(
    AI_INTERNAL_TOKEN=INTERNAL_TOKEN,
    KNOWLEDGE_INTERNAL_MAX_AGE_SECONDS=INTERNAL_MAX_AGE,
    KNOWLEDGE_NONCE_REDIS_URL=NONCE_REDIS_URL,
    STORAGES={
        "default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
        "staticfiles": {
            "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
        },
    },
)

PAGE_TEXT = "Returns are accepted within 30 days of delivery."
PAGE_URL = "https://shop.example.com/returns"
FETCHED_AT = "2026-12-10T10:00:00+00:00"


def _website_job(org, *, verified=False, version=1, source_name="Shop"):
    kb = KnowledgeBase.objects.create(organisation=org, name=f"Storefront {source_name}")
    source = KnowledgeSource.objects.create(
        organisation=org,
        knowledge_base=kb,
        source_type="website",
        name=source_name,
        original_location="https://shop.example.com/",
        config={"allowed_domains": ["shop.example.com"]},
        domain_verified_at=timezone.now() if verified else None,
    )
    return KnowledgeIngestionJob.objects.create(
        organisation=org, source=source, processing_version=version
    )


def _document_job(org):
    kb = KnowledgeBase.objects.create(organisation=org, name="Uploads")
    source = KnowledgeSource.objects.create(
        organisation=org, knowledge_base=kb, source_type="document", name="Returns policy"
    )
    return KnowledgeIngestionJob.objects.create(organisation=org, source=source)


def _page_body(text=PAGE_TEXT, url=PAGE_URL, sha=None):
    return {
        "source_url": url,
        "content_sha256": sha or hashlib.sha256(text.encode("utf-8")).hexdigest(),
        "text": text,
        "fetched_at": FETCHED_AT,
    }


def _encode(payload):
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode(
        "utf-8"
    )


def _pages_path(job):
    return f"/api/v1/knowledge/internal/jobs/{job.public_id}/pages/"


def _post_page(job, payload):
    body = _encode(payload)
    path = _pages_path(job)
    return APIClient().post(
        path,
        data=body,
        content_type="application/json",
        **sign_internal(path, body, method="POST"),
    )


def _get(path):
    return APIClient().get(path, **sign_internal(path, b"", method="GET"))


# --- signature and routing ---------------------------------------------------


@INTERNAL_OVERRIDES
@pytest.mark.django_db
def test_unsigned_page_post_is_rejected_and_stores_nothing():
    job = _website_job(make_org())
    response = APIClient().post(
        _pages_path(job),
        data=_encode(_page_body()),
        content_type="application/json",
    )
    assert response.status_code == 403
    assert KnowledgeDocument.objects.count() == 0


# --- page creation (signed) --------------------------------------------------


@needs_redis
@INTERNAL_OVERRIDES
@pytest.mark.django_db
def test_page_post_creates_one_pending_document_linked_to_the_job():
    job = _website_job(make_org())
    response = _post_page(job, _page_body())

    assert response.status_code == 201, response.content
    document = KnowledgeDocument.objects.get(crawl_job=job)
    assert document.source_url == PAGE_URL
    assert document.processing_state == KnowledgeDocument.ProcessingState.PENDING
    assert document.content_sha256 == hashlib.sha256(PAGE_TEXT.encode("utf-8")).hexdigest()
    assert document.file_size == len(PAGE_TEXT.encode("utf-8"))
    assert document.storage_key
    assert document.fetched_at is not None
    assert response.json()["id"] == str(document.public_id)


@needs_redis
@INTERNAL_OVERRIDES
@pytest.mark.django_db
def test_same_url_and_same_content_is_idempotent_on_retry():
    job = _website_job(make_org())
    first = _post_page(job, _page_body())
    second = _post_page(job, _page_body())

    assert first.status_code == 201
    assert second.status_code == 200
    assert KnowledgeDocument.objects.filter(crawl_job=job).count() == 1


@needs_redis
@INTERNAL_OVERRIDES
@pytest.mark.django_db
def test_same_url_with_different_content_is_a_conflict():
    job = _website_job(make_org())
    assert _post_page(job, _page_body()).status_code == 201
    changed = _post_page(job, _page_body(text="Returns now close after 14 days."))

    assert changed.status_code == 409
    assert KnowledgeDocument.objects.filter(crawl_job=job).count() == 1


@needs_redis
@INTERNAL_OVERRIDES
@pytest.mark.django_db
def test_hash_that_does_not_match_the_text_is_rejected():
    job = _website_job(make_org())
    response = _post_page(job, _page_body(sha="0" * 64))

    assert response.status_code == 400
    assert KnowledgeDocument.objects.count() == 0


@needs_redis
@INTERNAL_OVERRIDES
@pytest.mark.django_db
def test_page_over_the_text_cap_is_rejected():
    job = _website_job(make_org())
    too_big = "a" * (512 * 1024 + 1)
    response = _post_page(job, _page_body(text=too_big))

    assert response.status_code == 400
    assert KnowledgeDocument.objects.count() == 0


@needs_redis
@INTERNAL_OVERRIDES
@pytest.mark.django_db
def test_identical_text_on_another_page_is_reported_as_a_duplicate_not_stored_twice():
    job = _website_job(make_org())
    assert _post_page(job, _page_body(url=PAGE_URL)).status_code == 201
    response = _post_page(job, _page_body(url="https://shop.example.com/returns-policy"))

    assert response.status_code == 200
    assert response.json()["duplicate"] is True
    assert KnowledgeDocument.objects.filter(crawl_job=job).count() == 1


@needs_redis
@INTERNAL_OVERRIDES
@pytest.mark.django_db
def test_document_job_refuses_page_posts():
    job = _document_job(make_org())
    response = _post_page(job, _page_body())

    assert response.status_code == 409
    assert KnowledgeDocument.objects.count() == 0


@needs_redis
@INTERNAL_OVERRIDES
@pytest.mark.django_db
def test_completed_job_refuses_page_posts():
    job = _website_job(make_org())
    job.completed_at = timezone.now()
    job.save(update_fields=["completed_at"])

    response = _post_page(job, _page_body())

    assert response.status_code == 409
    assert KnowledgeDocument.objects.count() == 0


# --- page content (signed) ---------------------------------------------------


@needs_redis
@INTERNAL_OVERRIDES
@pytest.mark.django_db
def test_content_endpoint_returns_the_page_text_for_its_own_job():
    job = _website_job(make_org())
    created = _post_page(job, _page_body())
    document_id = created.json()["id"]

    response = _get(f"{_pages_path(job)}{document_id}/content/")

    assert response.status_code == 200
    assert b"".join(response.streaming_content) == PAGE_TEXT.encode("utf-8")


@needs_redis
@INTERNAL_OVERRIDES
@pytest.mark.django_db
def test_content_endpoint_refuses_a_page_that_belongs_to_another_job():
    org = make_org()
    owner_job = _website_job(org, source_name="Shop A")
    other_job = _website_job(org, source_name="Shop B")
    document_id = _post_page(owner_job, _page_body()).json()["id"]

    response = _get(f"{_pages_path(other_job)}{document_id}/content/")

    assert response.status_code == 404


# --- payload ------------------------------------------------------------------


@needs_redis
@INTERNAL_OVERRIDES
@pytest.mark.django_db
def test_payload_of_a_website_job_carries_the_website_block_and_its_pages():
    job = _website_job(make_org())
    document_id = _post_page(job, _page_body()).json()["id"]

    response = _get(f"/api/v1/knowledge/internal/jobs/{job.public_id}/payload/")

    assert response.status_code == 200
    body = response.json()
    assert body["document"] is None
    assert body["website"] == {
        "source_url": "https://shop.example.com/",
        "allowed_domains": ["shop.example.com"],
        "domain_verified": False,
    }
    assert body["pages"] == [
        {
            "id": document_id,
            "source_url": PAGE_URL,
            "content_sha256": hashlib.sha256(PAGE_TEXT.encode("utf-8")).hexdigest(),
            "fetched_at": FETCHED_AT,
        }
    ]


@needs_redis
@INTERNAL_OVERRIDES
@pytest.mark.django_db
def test_payload_of_a_document_job_has_no_website_block_or_pages():
    job = _document_job(make_org())

    response = _get(f"/api/v1/knowledge/internal/jobs/{job.public_id}/payload/")

    assert response.status_code == 200
    assert "website" not in response.json()
    assert "pages" not in response.json()


# --- status with page counts (signed) ----------------------------------------


@needs_redis
@INTERNAL_OVERRIDES
@pytest.mark.django_db
def test_status_update_records_pages_failed():
    job = _website_job(make_org())
    body = _encode({"extraction_status": "succeeded", "pages_processed": 2, "pages_failed": 1})
    path = f"/api/v1/knowledge/internal/jobs/{job.public_id}/status/"
    response = APIClient().patch(
        path,
        data=body,
        content_type="application/json",
        **sign_internal(path, body, method="PATCH"),
    )

    assert response.status_code == 204
    job.refresh_from_db()
    assert job.pages_processed == 2
    assert job.pages_failed == 1


# --- job completion (services) -----------------------------------------------


@pytest.mark.django_db
def test_successful_website_job_publishes_its_pages_and_supersedes_older_pages():
    org = make_org()
    old_job = _website_job(org, version=1)
    old_doc = KnowledgeDocument.objects.create(
        organisation=org,
        source=old_job.source,
        file_name="old",
        content_sha256="a" * 64,
        source_url=PAGE_URL,
        crawl_job=old_job,
        storage_key="k/old",
        processing_state=KnowledgeDocument.ProcessingState.AVAILABLE,
    )
    new_job = KnowledgeIngestionJob.objects.create(
        organisation=org, source=old_job.source, processing_version=2
    )
    new_doc = KnowledgeDocument.objects.create(
        organisation=org,
        source=old_job.source,
        file_name="new",
        content_sha256="b" * 64,
        source_url=PAGE_URL,
        crawl_job=new_job,
        storage_key="k/new",
        processing_state=KnowledgeDocument.ProcessingState.PENDING,
    )

    services.apply_job_status(
        job=new_job,
        extraction_status="succeeded",
        chunking_status="succeeded",
        embedding_status="succeeded",
    )

    old_doc.refresh_from_db()
    new_doc.refresh_from_db()
    assert new_doc.processing_state == KnowledgeDocument.ProcessingState.AVAILABLE
    assert old_doc.processing_state == KnowledgeDocument.ProcessingState.SUPERSEDED


@pytest.mark.django_db
def test_failed_website_job_marks_its_pages_failed():
    org = make_org()
    job = _website_job(org)
    doc = KnowledgeDocument.objects.create(
        organisation=org,
        source=job.source,
        file_name="p",
        content_sha256="c" * 64,
        source_url=PAGE_URL,
        crawl_job=job,
        storage_key="k/p",
        processing_state=KnowledgeDocument.ProcessingState.PENDING,
    )

    services.apply_job_status(job=job, mark_failed=True, failure_reason="embedding_failed")

    doc.refresh_from_db()
    assert doc.processing_state == KnowledgeDocument.ProcessingState.FAILED


# --- refresh gate (services) -------------------------------------------------


@pytest.mark.django_db
@override_settings(
    KNOWLEDGE_REFRESH_COOLDOWN_SECONDS=0, KNOWLEDGE_MAX_CONCURRENT_INGESTIONS_PER_ORG=10
)
def test_refresh_of_an_unverified_website_source_is_refused():
    job = _website_job(make_org(), verified=False)

    with pytest.raises(DomainValidationError):
        services.refresh_source(source=job.source)


@pytest.mark.django_db
@override_settings(
    KNOWLEDGE_REFRESH_COOLDOWN_SECONDS=0, KNOWLEDGE_MAX_CONCURRENT_INGESTIONS_PER_ORG=10
)
def test_refresh_of_a_verified_website_source_queues_a_job_without_a_document():
    job = _website_job(make_org(), verified=True)

    new_job = services.refresh_source(source=job.source)

    assert new_job.document is None
    assert new_job.processing_version == job.processing_version + 1


# --- model invariants ---------------------------------------------------------


@pytest.mark.django_db
def test_page_must_belong_to_the_same_organisation_as_its_crawl_job():
    job = _website_job(make_org(name="Org A", slug="org-a"))
    other_org = make_org(name="Org B", slug="org-b")
    page = KnowledgeDocument(
        organisation=other_org,
        source=job.source,
        file_name="p",
        content_sha256="d" * 64,
        source_url=PAGE_URL,
        crawl_job=job,
        storage_key="k/p",
    )

    with pytest.raises(ValidationError):
        page.save()


@pytest.mark.django_db
def test_database_refuses_two_pages_with_the_same_url_in_one_job():
    job = _website_job(make_org())
    KnowledgeDocument.objects.create(
        organisation=job.organisation,
        source=job.source,
        file_name="p1",
        content_sha256="e" * 64,
        source_url=PAGE_URL,
        crawl_job=job,
        storage_key="k/p1",
    )

    with pytest.raises(IntegrityError), transaction.atomic():
        KnowledgeDocument.objects.create(
            organisation=job.organisation,
            source=job.source,
            file_name="p2",
            content_sha256="f" * 64,
            source_url=PAGE_URL,
            crawl_job=job,
            storage_key="k/p2",
        )
