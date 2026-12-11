"""Task 5.06 — Knowledge tenant API (RED).

Written before the code exists (CLAUDE.md section 4, step 4). The knowledge API
(serializers, views, urls, services) and the `knowledge.create` permission seed
are NOT yet incorporated, so these tests are expected to fail until the owner
incorporates Appendix K (API) and Appendix A.3 (permission seed) of
docs/engineering/proposals/phase-07-consolidated-proposal.md.

Scope: the tenant-facing routes of section 5.4 and the rules of section 5.3.
The signed internal HMAC callbacks (`/internal/...`), the refresh/cooldown/
concurrency path, monotonic status, and the Celery sweepers get their own files
(test_internal_callback.py, test_refresh.py, test_apply_status.py,
test_tasks.py) at the same RED step — they depend on services/dispatch/tasks/
internal_auth and on Celery/Redis, which this file does not import.

Endpoint → required permission (section 5.4, P7-OD3):
- GET  /api/v1/knowledge/knowledge-bases/                       knowledge.view
- POST /api/v1/knowledge/knowledge-bases/                       knowledge.create
- GET  /api/v1/knowledge/knowledge-bases/{id}/                  knowledge.view
- POST /api/v1/knowledge/knowledge-bases/{id}/archive/          knowledge.archive
- GET  /api/v1/knowledge/knowledge-bases/{id}/sources/          knowledge.view
- POST /api/v1/knowledge/knowledge-bases/{id}/sources/          knowledge.source_create
- POST /api/v1/knowledge/knowledge-bases/{id}/documents/        knowledge.source_create
- DELETE /api/v1/knowledge/documents/{id}/                      knowledge.archive
- POST /api/v1/knowledge/sources/{id}/refresh/                  knowledge.ingest
- GET  /api/v1/knowledge/sources/{id}/status/                   knowledge.view
- DELETE /api/v1/knowledge/sources/{id}/                        knowledge.archive

Response shapes come from Appendix K.1 serializers: a knowledge base is
`{"id": <public_id uuid>, "name", "description", "status", "embedding_model_key",
"created_at", "updated_at"}`; errors carry `{"code": ...}` (validation_error,
conflict, not_found) as in Phase 5.

Host-side run (from the repo root): scripts/run-backend-tests.ps1 knowledge/tests/test_knowledge_api.py
"""

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from core.tests.api_test_helpers import (
    acting_as,
    grant_permission,
    make_member,
    make_org,
    make_owner,
    signed_in_client,
)
from knowledge.models import KnowledgeBase, KnowledgeDocument, KnowledgeSource

KB_URL = "/api/v1/knowledge/knowledge-bases/"
PDF_BYTES = b"%PDF-1.4\n% minimal test pdf\n"


def kb_url(public_id, action=""):
    base = f"{KB_URL}{public_id}/"
    return f"{base}{action}" if action else base


def source_url(public_id, action=""):
    base = f"/api/v1/knowledge/sources/{public_id}/"
    return f"{base}{action}" if action else base


def document_url(public_id):
    return f"/api/v1/knowledge/documents/{public_id}/"


def _owner_client(org, email="owner@example.com"):
    owner = make_owner(org, email)
    return acting_as(signed_in_client(owner.user), org)


def _make_kb(org, name="Returns policy", status="active"):
    return KnowledgeBase.objects.create(organisation=org, name=name, status=status)


def _make_source(org, kb=None, source_type="manual", name="Refund rules", status="active"):
    kb = kb or _make_kb(org, name=f"KB for {name}")
    return KnowledgeSource.objects.create(
        organisation=org, knowledge_base=kb, source_type=source_type, name=name, status=status
    )


def _make_document(org, source=None, content_sha256="c" * 64):
    source = source or _make_source(org, source_type="document", name="Uploads")
    return KnowledgeDocument.objects.create(
        organisation=org, source=source, file_name="returns.pdf", content_sha256=content_sha256
    )


# --- create knowledge base ---------------------------------------------------


@pytest.mark.django_db
def test_create_kb_returns_201_in_active_status():
    org = make_org()
    response = _owner_client(org).post(
        KB_URL, {"name": "Shipping FAQ", "description": "How we ship."}, format="json"
    )
    assert response.status_code == 201, response.content
    body = response.json()
    assert body["status"] == "active"
    assert body["name"] == "Shipping FAQ"
    assert "id" in body
    assert body["embedding_model_key"] == "amazon.titan-embed-text-v2:0@1024"


@pytest.mark.django_db
def test_create_kb_rules_blank_name_400_and_duplicate_409():
    org = make_org()
    client = _owner_client(org)

    blank = client.post(KB_URL, {"name": "   "}, format="json")
    assert blank.status_code == 400
    # A blank name is a serializer field error; core.exceptions keeps DRF's shape
    # ({"name": [...]}) rather than the domain {"detail","code"} envelope.
    assert "name" in blank.json()

    client.post(KB_URL, {"name": "Returns"}, format="json")
    duplicate = client.post(KB_URL, {"name": "returns"}, format="json")
    assert duplicate.status_code == 409
    assert duplicate.json()["code"] == "conflict"


@pytest.mark.django_db
def test_create_kb_over_per_org_limit_returns_400():
    from django.conf import settings

    org = make_org()
    client = _owner_client(org)
    limit = settings.KNOWLEDGE_MAX_KBS_PER_ORG
    for index in range(limit):
        created = client.post(KB_URL, {"name": f"KB {index}"}, format="json")
        assert created.status_code == 201, created.content
    over = client.post(KB_URL, {"name": "One too many"}, format="json")
    assert over.status_code == 400
    assert over.json()["code"] == "validation_error"


@pytest.mark.django_db
def test_list_knowledge_bases_is_paginated_and_tenant_scoped():
    org = make_org()
    _make_kb(org, name="Mine")
    other_org = make_org(name="Beta Goods")
    _make_kb(other_org, name="Theirs")
    response = _owner_client(org).get(KB_URL)
    assert response.status_code == 200, response.content
    body = response.json()
    assert {"count", "results"} <= set(body)
    names = {row["name"] for row in body["results"]}
    assert names == {"Mine"}


# --- permissions per route ---------------------------------------------------


@pytest.mark.django_db
def test_permissions_per_route_rejects_a_member_without_the_key():
    """Each protected route refuses a member who lacks its required permission.

    The member holds one unrelated permission (members.invite), so the refusal is
    the per-route gate, not a missing membership. A refused protected request is
    403; it must never be 200/201.
    """
    org = make_org()
    kb = _make_kb(org)
    source = _make_source(org, kb=kb)
    member = grant_permission(org, make_member(org, "weak@example.com"), "members.invite")
    client = acting_as(signed_in_client(member.user), org)

    cases = [
        ("post", KB_URL, {"name": "x"}),
        ("get", kb_url(kb.public_id), None),
        ("post", kb_url(kb.public_id, "archive/"), None),
        ("get", kb_url(kb.public_id, "sources/"), None),
        ("post", kb_url(kb.public_id, "sources/"), {"source_type": "manual", "content": "x"}),
        ("get", source_url(source.public_id, "status/"), None),
        ("post", source_url(source.public_id, "refresh/"), None),
        ("delete", source_url(source.public_id), None),
        # NOTE: DELETE /knowledge/documents/{id}/ is listed in proposal §5.4 but
        # has no view/route in Appendix K.6/K.7. Flagged to the owner; omitted
        # here until the endpoint exists.
    ]
    for method, url, payload in cases:
        call = getattr(client, method)
        response = call(url, payload, format="json") if payload is not None else call(url)
        assert response.status_code == 403, f"{method.upper()} {url} -> {response.status_code}"


# --- cross-tenant isolation --------------------------------------------------


@pytest.mark.django_db
def test_cross_tenant_access_returns_404_not_403():
    owner_org = make_org(name="Beta Goods")
    kb = _make_kb(owner_org, name="Beta KB")
    source = _make_source(owner_org, kb=kb, name="Beta source")

    other_org = make_org(name="Acme Retail")
    client = _owner_client(other_org, email="acme-owner@example.com")

    for url in (kb_url(kb.public_id), source_url(source.public_id, "status/")):
        response = client.get(url)
        assert response.status_code == 404, f"{url} -> {response.status_code}"
        assert response.json()["code"] == "not_found"


# --- add source validation ---------------------------------------------------


@pytest.mark.django_db
def test_add_source_validation_website_and_manual():
    org = make_org()
    kb = _make_kb(org)
    client = _owner_client(org)
    url = kb_url(kb.public_id, "sources/")

    website_no_url = client.post(
        url,
        {"source_type": "website", "name": "Store", "config": {"allowed_domains": ["x.com"]}},
        format="json",
    )
    assert website_no_url.status_code == 400

    website_no_domains = client.post(
        url,
        {"source_type": "website", "name": "Store", "original_location": "https://x.com"},
        format="json",
    )
    assert website_no_domains.status_code == 400

    manual_blank = client.post(
        url, {"source_type": "manual", "name": "Policy", "content": "   "}, format="json"
    )
    assert manual_blank.status_code == 400

    manual_ok = client.post(
        url,
        {"source_type": "manual", "name": "Policy", "content": "Free returns in 30 days."},
        format="json",
    )
    assert manual_ok.status_code == 201, manual_ok.content
    assert manual_ok.json()["source_type"] == "manual"


# --- document upload ---------------------------------------------------------


@pytest.mark.django_db
def test_upload_rejects_empty_file():
    org = make_org()
    kb = _make_kb(org)
    client = _owner_client(org)
    empty = SimpleUploadedFile("empty.pdf", b"", content_type="application/pdf")
    response = client.post(kb_url(kb.public_id, "documents/"), {"file": empty}, format="multipart")
    assert response.status_code == 400


@pytest.mark.django_db
def test_upload_stores_a_reference_not_the_bytes():
    org = make_org()
    kb = _make_kb(org)
    client = _owner_client(org)
    upload = SimpleUploadedFile("returns.pdf", PDF_BYTES, content_type="application/pdf")
    response = client.post(kb_url(kb.public_id, "documents/"), {"file": upload}, format="multipart")
    assert response.status_code == 201, response.content
    # Upload returns {"source": {...}, "document": {...}} (Appendix K.6).
    document = KnowledgeDocument.objects.get(public_id=response.json()["document"]["id"])
    assert document.storage_key  # an opaque reference was stored
    assert PDF_BYTES.decode("latin-1") not in document.storage_key


@pytest.mark.django_db
def test_upload_of_identical_bytes_creates_a_second_source():
    # Appendix K.3 `upload_document` creates a NEW KnowledgeSource per upload and
    # scopes the content-hash dedup to that new source, so two uploads of the same
    # bytes are both accepted. The §9 matrix lists "dedup" for uploads, but the
    # delivered design only dedups manual re-add within one source. Flagged to the
    # owner; this test pins the delivered behaviour.
    org = make_org()
    kb = _make_kb(org)
    client = _owner_client(org)
    first = client.post(
        kb_url(kb.public_id, "documents/"),
        {"file": SimpleUploadedFile("a.pdf", PDF_BYTES, content_type="application/pdf")},
        format="multipart",
    )
    assert first.status_code == 201, first.content
    second = client.post(
        kb_url(kb.public_id, "documents/"),
        {"file": SimpleUploadedFile("b.pdf", PDF_BYTES, content_type="application/pdf")},
        format="multipart",
    )
    assert second.status_code == 201, second.content
    assert first.json()["source"]["id"] != second.json()["source"]["id"]


# --- remove is a soft archive ------------------------------------------------


@pytest.mark.django_db
def test_remove_source_archives_and_keeps_the_row():
    org = make_org()
    source = _make_source(org)
    response = _owner_client(org).delete(source_url(source.public_id))
    assert response.status_code in (200, 204), response.content
    source.refresh_from_db()
    assert source.status == "archived"
    assert KnowledgeSource.objects.filter(pk=source.pk).exists()
