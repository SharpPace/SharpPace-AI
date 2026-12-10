"""Tasks 5.01 and 5.12 — API conventions and cross-cutting checks (RED).

Written before the code exists (CLAUDE.md section 4, step 4). Expected to fail until
the code in docs/engineering/proposals/phase-05-consolidated-proposal.md is
incorporated.

Encoded decisions: P5-E1 (error shape), O-5 (tenant_write throttle, 60/min).
"""

import uuid
from pathlib import Path

import pytest
from django.conf import settings
from django.urls import reverse

PHASE5_ROUTES = [
    ("organisation-list", {}),
    ("organisation-current", {}),
    ("organisation-member-detail", {"public_id": uuid.uuid4()}),
    ("organisation-member-suspend", {"public_id": uuid.uuid4()}),
    ("organisation-member-remove", {"public_id": uuid.uuid4()}),
    ("member-role-assign", {"public_id": uuid.uuid4()}),
    ("member-role-revoke", {"public_id": uuid.uuid4(), "role_public_id": uuid.uuid4()}),
    ("role-list", {}),
    ("role-detail", {"public_id": uuid.uuid4()}),
    ("role-permissions", {"public_id": uuid.uuid4()}),
    ("agent-list", {}),
    ("agent-detail", {"public_id": uuid.uuid4()}),
    ("agent-version-list", {"public_id": uuid.uuid4()}),
    ("agent-version-publish", {"public_id": uuid.uuid4(), "version_public_id": uuid.uuid4()}),
    ("agent-pause", {"public_id": uuid.uuid4()}),
    ("agent-resume", {"public_id": uuid.uuid4()}),
    ("agent-archive", {"public_id": uuid.uuid4()}),
    ("audit-authorization-events", {}),
    ("audit-domain-events", {}),
]

# core/tests -> core -> app -> backend -> repo root
CONVENTIONS_DOC = (
    Path(__file__).resolve().parents[4]
    / "docs"
    / "engineering"
    / "architecture"
    / "api-conventions.md"
)


@pytest.mark.unit
@pytest.mark.parametrize(("name", "kwargs"), PHASE5_ROUTES)
def test_every_phase5_route_is_under_the_versioned_api_prefix(name, kwargs):
    path = reverse(name, kwargs=kwargs)

    assert path.startswith("/api/v1/")


@pytest.mark.unit
def test_tenant_write_throttle_is_defined_with_the_tenant_write_scope():
    from core.throttles import TenantWriteThrottle

    assert TenantWriteThrottle.scope == "tenant_write"


@pytest.mark.unit
def test_tenant_write_rate_is_sixty_per_minute():
    assert settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]["tenant_write"] == "60/min"


@pytest.mark.unit
def test_api_conventions_document_exists_and_records_the_error_shape():
    text = CONVENTIONS_DOC.read_text(encoding="utf-8")

    assert '"detail": "<safe message>", "code": "<code>"' in text
    assert "/api/v1/" in text
    assert "404" in text
