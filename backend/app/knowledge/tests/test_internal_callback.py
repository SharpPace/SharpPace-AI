"""Task 5.06 — signed internal callback endpoints (RED).

Written before the code exists (CLAUDE.md section 4, step 4). This file is
black-box: it drives the `/api/v1/knowledge/internal/...` HTTP routes rather
than importing the view code, so it collects now and fails because the routes
are not mounted (Appendix K views/urls not incorporated). That is the red state.

Covers the K.9 `test_internal_callback.py` rows (section 5.4):
- A bad/stale/missing signature is rejected *before* any DB work. The views have
  empty authentication_classes, so DRF turns the raised AuthenticationFailed into
  403 (not the 401 named in proposal §5.4 — there is no auth scheme to challenge).
  The security property (reject before DB) holds; the status-code deviation from
  §5.4 is flagged to the owner. These cases need no Redis.
- A valid signature updates the job (204); a replayed nonce is rejected; an
  unknown job id is 404; the signed content endpoint streams the stored bytes.
  These reach the Redis nonce store, so they are marked integration and skip
  when no Redis is reachable at KNOWLEDGE_NONCE_REDIS_URL.

Host-side run (from the repo root): scripts/run-backend-tests.ps1 knowledge/tests/test_internal_callback.py
"""

import hashlib
import hmac
import json
import time
import uuid

import pytest
from django.test import override_settings
from rest_framework.test import APIClient

from knowledge.models import (
    KnowledgeBase,
    KnowledgeDocument,
    KnowledgeIngestionJob,
    KnowledgeSource,
)
from knowledge.tests.helpers import make_org

try:  # redis is an Appendix L dependency; may be absent before incorporation.
    import redis as _redis
except ImportError:  # pragma: no cover - exercised only without the package
    _redis = None

TOKEN = "callback-internal-token"  # noqa: S105 - test fixture
NONCE_REDIS_URL = "redis://127.0.0.1:6379/1"
MAX_AGE = 300


def _redis_available():
    if _redis is None:
        return False
    try:
        client = _redis.Redis.from_url(NONCE_REDIS_URL, socket_connect_timeout=0.25)
        client.ping()
        return True
    except Exception:  # noqa: BLE001 - any failure means "no Redis for this run"
        return False


needs_redis = pytest.mark.skipif(not _redis_available(), reason="no Redis at nonce URL")


def _sign(path, body, *, method="PATCH", ts=None, nonce=None):
    ts = int(time.time()) if ts is None else ts
    nonce = nonce or uuid.uuid4().hex
    digest = hashlib.sha256(body).hexdigest()
    canonical = f"{method.upper()}.{path}.{ts}.{nonce}.{digest}".encode()
    signature = hmac.new(TOKEN.encode(), canonical, hashlib.sha256).hexdigest()
    return {
        "HTTP_X_SHARPPACE_TIMESTAMP": str(ts),
        "HTTP_X_SHARPPACE_NONCE": nonce,
        "HTTP_X_SHARPPACE_SIGNATURE": signature,
    }


def status_url(public_id):
    return f"/api/v1/knowledge/internal/jobs/{public_id}/status/"


def content_url(public_id):
    return f"/api/v1/knowledge/internal/jobs/{public_id}/content/"


def _make_job(org, *, with_document=False):
    kb = KnowledgeBase.objects.create(organisation=org, name="KB")
    source = KnowledgeSource.objects.create(
        organisation=org, knowledge_base=kb, source_type="document", name="Uploads"
    )
    document = None
    if with_document:
        document = KnowledgeDocument.objects.create(
            organisation=org,
            source=source,
            file_name="returns.pdf",
            content_sha256="d" * 64,
            storage_key=f"knowledge/{org.id}/{source.public_id}/returns.pdf",
        )
    return KnowledgeIngestionJob.objects.create(organisation=org, source=source, document=document)


# --- signature rejection (no Redis needed) -----------------------------------


@override_settings(
    AI_INTERNAL_TOKEN=TOKEN,
    KNOWLEDGE_INTERNAL_MAX_AGE_SECONDS=MAX_AGE,
    KNOWLEDGE_NONCE_REDIS_URL=NONCE_REDIS_URL,
)
@pytest.mark.django_db
def test_missing_signature_headers_are_rejected():
    org = make_org()
    job = _make_job(org)
    response = APIClient().patch(
        status_url(job.public_id),
        data=json.dumps({"extraction_status": "running"}),
        content_type="application/json",
    )
    assert response.status_code == 403, response.content


@override_settings(
    AI_INTERNAL_TOKEN=TOKEN,
    KNOWLEDGE_INTERNAL_MAX_AGE_SECONDS=MAX_AGE,
    KNOWLEDGE_NONCE_REDIS_URL=NONCE_REDIS_URL,
)
@pytest.mark.django_db
def test_bad_signature_is_rejected():
    org = make_org()
    job = _make_job(org)
    url = status_url(job.public_id)
    body = json.dumps({"extraction_status": "running"}).encode()
    headers = _sign(url, body)
    headers["HTTP_X_SHARPPACE_SIGNATURE"] = "deadbeef"
    response = APIClient().patch(url, data=body, content_type="application/json", **headers)
    assert response.status_code == 403, response.content


@override_settings(
    AI_INTERNAL_TOKEN=TOKEN,
    KNOWLEDGE_INTERNAL_MAX_AGE_SECONDS=MAX_AGE,
    KNOWLEDGE_NONCE_REDIS_URL=NONCE_REDIS_URL,
)
@pytest.mark.django_db
def test_stale_timestamp_is_rejected():
    org = make_org()
    job = _make_job(org)
    url = status_url(job.public_id)
    body = json.dumps({"extraction_status": "running"}).encode()
    headers = _sign(url, body, ts=int(time.time()) - 10_000)
    response = APIClient().patch(url, data=body, content_type="application/json", **headers)
    assert response.status_code == 403, response.content


# --- valid path (needs Redis) ------------------------------------------------


@needs_redis
@override_settings(
    AI_INTERNAL_TOKEN=TOKEN,
    KNOWLEDGE_INTERNAL_MAX_AGE_SECONDS=MAX_AGE,
    KNOWLEDGE_NONCE_REDIS_URL=NONCE_REDIS_URL,
)
@pytest.mark.integration
@pytest.mark.django_db
def test_valid_signature_updates_the_job_204():
    org = make_org()
    job = _make_job(org)
    url = status_url(job.public_id)
    body = json.dumps({"extraction_status": "running"}).encode()
    response = APIClient().patch(
        url, data=body, content_type="application/json", **_sign(url, body)
    )
    assert response.status_code == 204, response.content
    job.refresh_from_db()
    assert job.extraction_status == "running"
    assert job.last_heartbeat_at is not None


@needs_redis
@override_settings(
    AI_INTERNAL_TOKEN=TOKEN,
    KNOWLEDGE_INTERNAL_MAX_AGE_SECONDS=MAX_AGE,
    KNOWLEDGE_NONCE_REDIS_URL=NONCE_REDIS_URL,
)
@pytest.mark.integration
@pytest.mark.django_db
def test_replayed_nonce_is_rejected():
    org = make_org()
    job = _make_job(org)
    url = status_url(job.public_id)
    body = json.dumps({"extraction_status": "running"}).encode()
    # A unique nonce per run: the Redis nonce store is real and shared across
    # test runs, so a hard-coded nonce would already be consumed.
    headers = _sign(url, body, nonce=uuid.uuid4().hex)
    first = APIClient().patch(url, data=body, content_type="application/json", **headers)
    assert first.status_code == 204, first.content
    second = APIClient().patch(url, data=body, content_type="application/json", **headers)
    assert second.status_code == 403


@needs_redis
@override_settings(
    AI_INTERNAL_TOKEN=TOKEN,
    KNOWLEDGE_INTERNAL_MAX_AGE_SECONDS=MAX_AGE,
    KNOWLEDGE_NONCE_REDIS_URL=NONCE_REDIS_URL,
)
@pytest.mark.integration
@pytest.mark.django_db
def test_unknown_job_with_valid_signature_is_404():
    missing = uuid.uuid4()
    url = status_url(missing)
    body = json.dumps({"extraction_status": "running"}).encode()
    response = APIClient().patch(
        url, data=body, content_type="application/json", **_sign(url, body)
    )
    assert response.status_code == 404


@needs_redis
@override_settings(
    AI_INTERNAL_TOKEN=TOKEN,
    KNOWLEDGE_INTERNAL_MAX_AGE_SECONDS=MAX_AGE,
    KNOWLEDGE_NONCE_REDIS_URL=NONCE_REDIS_URL,
)
@pytest.mark.integration
@pytest.mark.django_db
def test_signed_content_endpoint_streams_stored_bytes():
    from django.core.files.base import ContentFile
    from django.core.files.storage import default_storage

    org = make_org()
    job = _make_job(org, with_document=True)
    default_storage.save(job.document.storage_key, ContentFile(b"%PDF-1.4 stored"))
    url = content_url(job.public_id)
    response = APIClient().get(url, **_sign(url, b"", method="GET"))
    assert response.status_code == 200
    streamed = b"".join(response.streaming_content)
    assert streamed == b"%PDF-1.4 stored"
