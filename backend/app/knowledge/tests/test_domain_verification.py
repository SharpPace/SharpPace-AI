"""Task 7.02b — Domain ownership verification for website sources (RED).

Written before the code exists (CLAUDE.md section 4, step 4). RED until the owner
incorporates docs/engineering/proposals/task-7.02b-domain-verification-proposal.md.

Until then these fail for three reasons, each visible in the test output:
- the `KnowledgeDomainVerification` model and its migration do not exist
  (`LookupError` from apps.get_model), so model and row assertions fail;
- the verification routes under /knowledge/sources/<id>/verifications/ do not exist
  (404 instead of 201/200/400/403/409);
- `knowledge.verification` and `knowledge.domain_check_client` do not exist, so the
  monkeypatched AI check cannot be installed (ModuleNotFoundError).

The AI service is replaced by a fake at `knowledge.verification.request_domain_check`.
No test touches the network or a real AI service.

Permissions (proposal V4): `knowledge.view` for GET status, `knowledge.ingest` for
start and check. Cross-tenant access returns 404 (test_knowledge_api.py convention).

Host-side run (from the repo root): scripts/run-backend-tests.ps1 knowledge/tests/test_domain_verification.py
"""

from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.apps import apps
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from core.tests.api_test_helpers import (
    acting_as,
    grant_permission,
    make_member,
    make_org,
    make_owner,
    signed_in_client,
)

SITE = "shop.example.com"
SECOND_SITE = "shop-eu.example.com"
VERIFY_FILE = "https://shop.example.com/.well-known/sharppace-verify.txt"
CHECK_TARGET = "knowledge.verification.request_domain_check"


# --- helpers ------------------------------------------------------------------


def _row_model():
    return apps.get_model("knowledge", "KnowledgeDomainVerification")


def _source_model():
    return apps.get_model("knowledge", "KnowledgeSource")


def _verifications_url(source, action=""):
    return f"/api/v1/knowledge/sources/{source.public_id}/verifications/{action}"


def _check_url(source):
    return _verifications_url(source, "check/")


def _website(org, *, domains=(SITE,), name="Shop", verified=False, status="active"):
    kb = apps.get_model("knowledge", "KnowledgeBase").objects.create(
        organisation=org, name=f"KB {name}"
    )
    return _source_model().objects.create(
        organisation=org,
        knowledge_base=kb,
        source_type="website",
        name=name,
        original_location=f"https://{domains[0]}/",
        config={"allowed_domains": list(domains)},
        domain_verified_at=timezone.now() if verified else None,
        status=status,
    )


def _document_source(org):
    kb = apps.get_model("knowledge", "KnowledgeBase").objects.create(
        organisation=org, name="Uploads"
    )
    return _source_model().objects.create(
        organisation=org, knowledge_base=kb, source_type="document", name="Policy"
    )


def _owner(org, email="owner-7-02b@example.com"):
    return acting_as(signed_in_client(make_owner(org, email).user), org)


def _viewer(org, permission_key, email):
    member = grant_permission(org, make_member(org, email), permission_key)
    return acting_as(signed_in_client(member.user), org)


def _row(source, domain=SITE):
    return _row_model().objects.get(source=source, domain=domain)


class FakeCheck:
    """Stands in for the AI check. Records every call and whether a DB transaction was open."""

    def __init__(self, *, verified=False, reason="mismatch", on_call=None, error=None):
        self.verified = verified
        self.reason = reason
        self.on_call = on_call
        self.error = error
        self.calls = []

    def __call__(self, *, domain, token):
        from django.db import connection

        self.calls.append(
            {"domain": domain, "token": token, "open_blocks": len(connection.savepoint_ids)}
        )
        if self.on_call is not None:
            self.on_call(domain, token)
        if self.error is not None:
            raise self.error
        return SimpleNamespace(verified=self.verified, reason=self.reason)


def _patch_check(monkeypatch, fake):
    monkeypatch.setattr(CHECK_TARGET, fake)
    return fake


# --- start: issuing the token ----------------------------------------------------


@pytest.mark.django_db
def test_start_issues_a_token_and_returns_the_publish_instructions():
    org = make_org()
    source = _website(org)

    response = _owner(org).post(_verifications_url(source), {"domain": SITE}, format="json")

    assert response.status_code == 201, response.content
    body = response.json()
    assert body["domain"] == SITE
    assert body["url"] == VERIFY_FILE
    assert len(body["token"]) >= 32
    assert _row(source).token == body["token"]


@pytest.mark.django_db
def test_start_expires_the_token_after_seven_days():
    org = make_org()
    source = _website(org)

    response = _owner(org).post(_verifications_url(source), {"domain": SITE}, format="json")

    expires_at = (
        apps.get_model("knowledge", "KnowledgeDomainVerification")
        .objects.get(source=source, domain=SITE)
        .expires_at
    )
    assert response.status_code == 201, response.content
    assert abs(expires_at - (timezone.now() + timedelta(days=7))) < timedelta(minutes=1)


@pytest.mark.django_db
def test_start_normalises_the_domain_before_matching_it():
    org = make_org()
    source = _website(org)

    response = _owner(org).post(
        _verifications_url(source), {"domain": "  Shop.Example.com. "}, format="json"
    )

    assert response.status_code == 201, response.content
    assert response.json()["domain"] == SITE


@pytest.mark.django_db
def test_start_refuses_a_domain_that_is_not_in_the_allowed_domains():
    org = make_org()
    source = _website(org, domains=(SITE,))

    response = _owner(org).post(
        _verifications_url(source), {"domain": "elsewhere.example.net"}, format="json"
    )

    assert response.status_code == 400, response.content


@pytest.mark.django_db
def test_start_refuses_a_document_source():
    org = make_org()
    source = _document_source(org)

    response = _owner(org).post(_verifications_url(source), {"domain": SITE}, format="json")

    assert response.status_code == 400, response.content


@pytest.mark.django_db
def test_start_refuses_an_archived_source():
    org = make_org()
    source = _website(org, status="archived")

    response = _owner(org).post(_verifications_url(source), {"domain": SITE}, format="json")

    assert response.status_code == 400, response.content


@pytest.mark.django_db
def test_start_on_an_already_verified_domain_keeps_the_verification():
    org = make_org()
    source = _website(org)
    client = _owner(org)
    client.post(_verifications_url(source), {"domain": SITE}, format="json")
    row = _row(source)
    row.verified_at = timezone.now()
    row.token = ""
    row.save(update_fields=["verified_at", "token"])
    verified_at = row.verified_at

    response = client.post(_verifications_url(source), {"domain": SITE}, format="json")

    assert response.status_code == 201, response.content
    row.refresh_from_db()
    assert row.token == ""
    assert row.verified_at == verified_at


# --- check: fetching and recording the answer -------------------------------------


@pytest.mark.django_db
def test_check_is_refused_before_a_verification_is_started(monkeypatch):
    org = make_org()
    source = _website(org)
    fake = _patch_check(monkeypatch, FakeCheck(verified=True, reason="ok"))

    response = _owner(org).post(_check_url(source), {"domain": SITE}, format="json")

    assert response.status_code == 400, response.content
    assert fake.calls == []


@pytest.mark.django_db
def test_check_is_refused_after_the_token_has_expired_and_does_not_count_an_attempt(monkeypatch):
    org = make_org()
    source = _website(org)
    client = _owner(org)
    client.post(_verifications_url(source), {"domain": SITE}, format="json")
    _row_model().objects.filter(source=source, domain=SITE).update(
        expires_at=timezone.now() - timedelta(minutes=1)
    )
    fake = _patch_check(monkeypatch, FakeCheck(verified=True, reason="ok"))

    response = client.post(_check_url(source), {"domain": SITE}, format="json")

    assert response.status_code == 400, response.content
    assert _row(source).attempts == 0
    assert fake.calls == []


@pytest.mark.django_db
def test_check_sends_the_domain_and_the_issued_token_to_the_ai_service(monkeypatch):
    org = make_org()
    source = _website(org)
    client = _owner(org)
    issued = client.post(_verifications_url(source), {"domain": SITE}, format="json").json()
    fake = _patch_check(monkeypatch, FakeCheck(verified=False, reason="mismatch"))

    response = client.post(_check_url(source), {"domain": SITE}, format="json")

    assert response.status_code == 200, response.content
    assert fake.calls[0]["domain"] == SITE
    assert fake.calls[0]["token"] == issued["token"]


@pytest.mark.django_db
def test_network_call_runs_outside_any_database_transaction(monkeypatch):
    """No atomic block may be open around the AI call beyond the test's own baseline.

    Not transaction=True: a transactional test flushes the seeded permission catalogue
    for every later test in the run.
    """
    from django.db import connection

    org = make_org()
    source = _website(org)
    client = _owner(org)
    client.post(_verifications_url(source), {"domain": SITE}, format="json")
    fake = _patch_check(monkeypatch, FakeCheck(verified=False, reason="mismatch"))
    baseline = len(connection.savepoint_ids)

    check = client.post(_check_url(source), {"domain": SITE}, format="json")

    assert check.status_code == 200, check.content
    assert fake.calls, "the AI check was never called"
    assert fake.calls[0]["open_blocks"] == baseline


@pytest.mark.django_db
def test_successful_check_records_the_domain_as_verified_and_clears_the_token(monkeypatch):
    org = make_org()
    source = _website(org)
    client = _owner(org)
    client.post(_verifications_url(source), {"domain": SITE}, format="json")
    _patch_check(monkeypatch, FakeCheck(verified=True, reason="ok"))

    response = client.post(_check_url(source), {"domain": SITE}, format="json")

    assert response.status_code == 200, response.content
    assert response.json()["verified"] is True
    row = _row(source)
    assert row.verified_at is not None
    assert row.token == ""
    assert row.expires_at is None


@pytest.mark.django_db
def test_failed_check_records_the_reason_and_leaves_the_domain_unverified(monkeypatch):
    org = make_org()
    source = _website(org)
    client = _owner(org)
    client.post(_verifications_url(source), {"domain": SITE}, format="json")
    _patch_check(monkeypatch, FakeCheck(verified=False, reason="not_found"))

    response = client.post(_check_url(source), {"domain": SITE}, format="json")

    assert response.status_code == 200, response.content
    body = response.json()
    assert body["verified"] is False
    assert body["last_reason"] == "not_found"
    row = _row(source)
    assert row.verified_at is None
    assert row.token != ""


@pytest.mark.django_db
def test_eleventh_check_is_refused_and_exactly_ten_reach_the_ai_service(monkeypatch):
    org = make_org()
    source = _website(org)
    client = _owner(org)
    client.post(_verifications_url(source), {"domain": SITE}, format="json")
    fake = _patch_check(monkeypatch, FakeCheck(verified=False, reason="mismatch"))

    for _ in range(10):
        assert client.post(_check_url(source), {"domain": SITE}, format="json").status_code == 200
    over = client.post(_check_url(source), {"domain": SITE}, format="json")

    assert over.status_code == 409, over.content
    assert over.json()["code"] == "conflict"
    assert _row(source).attempts == 10
    assert len(fake.calls) == 10


@pytest.mark.django_db
def test_restarting_during_the_fetch_discards_the_stale_answer(monkeypatch):
    org = make_org()
    source = _website(org)
    client = _owner(org)
    client.post(_verifications_url(source), {"domain": SITE}, format="json")

    def restart(domain, token):
        _row_model().objects.filter(source=source, domain=domain).update(
            token="restarted-token-" + "x" * 40
        )

    _patch_check(monkeypatch, FakeCheck(verified=True, reason="ok", on_call=restart))

    response = client.post(_check_url(source), {"domain": SITE}, format="json")

    assert response.status_code == 409, response.content
    row = _row(source)
    assert row.verified_at is None
    assert row.token == "restarted-token-" + "x" * 40


@pytest.mark.django_db
def test_ai_service_unavailable_is_a_retryable_conflict_and_the_attempt_still_counts(monkeypatch):
    from knowledge.domain_check_client import DomainCheckUnavailable

    org = make_org()
    source = _website(org)
    client = _owner(org)
    client.post(_verifications_url(source), {"domain": SITE}, format="json")
    _patch_check(
        monkeypatch, FakeCheck(error=DomainCheckUnavailable("the AI service did not answer"))
    )

    response = client.post(_check_url(source), {"domain": SITE}, format="json")

    assert response.status_code == 409, response.content
    assert _row(source).attempts == 1
    assert _row(source).verified_at is None


@pytest.mark.django_db
def test_source_is_marked_verified_only_when_every_allowed_domain_is(monkeypatch):
    org = make_org()
    source = _website(org, domains=(SITE, SECOND_SITE))
    client = _owner(org)
    client.post(_verifications_url(source), {"domain": SITE}, format="json")
    client.post(_verifications_url(source), {"domain": SECOND_SITE}, format="json")
    _patch_check(monkeypatch, FakeCheck(verified=True, reason="ok"))

    client.post(_check_url(source), {"domain": SITE}, format="json")
    source.refresh_from_db()
    assert source.domain_verified_at is None

    client.post(_check_url(source), {"domain": SECOND_SITE}, format="json")
    source.refresh_from_db()
    assert source.domain_verified_at is not None


# --- status -------------------------------------------------------------------------


@pytest.mark.django_db
def test_status_lists_each_domain_and_never_includes_the_token():
    org = make_org()
    source = _website(org)
    client = _owner(org)
    issued = client.post(_verifications_url(source), {"domain": SITE}, format="json").json()

    response = client.get(_verifications_url(source))

    assert response.status_code == 200, response.content
    rows = response.json()
    assert [row["domain"] for row in rows] == [SITE]
    assert rows[0]["verified"] is False
    assert "token" not in rows[0]
    assert issued["token"].encode() not in response.content


# --- permissions and tenancy ----------------------------------------------------------


@pytest.mark.django_db
def test_viewer_may_read_status_but_not_start_or_check(monkeypatch):
    org = make_org()
    source = _website(org)
    _owner(org).post(_verifications_url(source), {"domain": SITE}, format="json")
    viewer = _viewer(org, "knowledge.view", "viewer-7-02b@example.com")
    fake = _patch_check(monkeypatch, FakeCheck(verified=True, reason="ok"))

    assert viewer.get(_verifications_url(source)).status_code == 200
    assert (
        viewer.post(_verifications_url(source), {"domain": SITE}, format="json").status_code == 403
    )
    assert viewer.post(_check_url(source), {"domain": SITE}, format="json").status_code == 403
    assert fake.calls == []


@pytest.mark.django_db
def test_ingest_permission_is_enough_to_start_and_check(monkeypatch):
    org = make_org()
    source = _website(org)
    operator = _viewer(org, "knowledge.ingest", "operator-7-02b@example.com")
    _patch_check(monkeypatch, FakeCheck(verified=True, reason="ok"))

    started = operator.post(_verifications_url(source), {"domain": SITE}, format="json")
    checked = operator.post(_check_url(source), {"domain": SITE}, format="json")

    assert started.status_code == 201, started.content
    assert checked.status_code == 200, checked.content


@pytest.mark.django_db
def test_another_organisations_source_is_not_found(monkeypatch):
    owner_org = make_org(name="Beta Goods")
    source = _website(owner_org)
    other_org = make_org(name="Acme Retail")
    client = _owner(other_org, email="acme-owner-7-02b@example.com")
    _patch_check(monkeypatch, FakeCheck(verified=True, reason="ok"))

    for response in (
        client.get(_verifications_url(source)),
        client.post(_verifications_url(source), {"domain": SITE}, format="json"),
        client.post(_check_url(source), {"domain": SITE}, format="json"),
    ):
        assert response.status_code == 404, response.content
        assert response.json()["code"] == "not_found"


# --- model invariants -------------------------------------------------------------------


@pytest.mark.django_db
def test_verification_row_must_belong_to_its_sources_organisation():
    org = make_org(name="Org A", slug="org-a-7-02b")
    other_org = make_org(name="Org B", slug="org-b-7-02b")
    source = _website(org)

    row = _row_model()(organisation=other_org, source=source, domain=SITE)

    with pytest.raises(ValidationError):
        row.save()


@pytest.mark.django_db
def test_database_allows_one_row_per_source_and_domain():
    org = make_org()
    source = _website(org)
    _row_model().objects.create(organisation=org, source=source, domain=SITE)

    with pytest.raises(IntegrityError), transaction.atomic():
        _row_model().objects.create(organisation=org, source=source, domain=SITE)


@pytest.mark.django_db
def test_database_caps_attempts_at_ten():
    org = make_org()
    source = _website(org)

    with pytest.raises(IntegrityError), transaction.atomic():
        _row_model().objects.create(organisation=org, source=source, domain=SITE, attempts=11)


@pytest.mark.django_db
def test_database_refuses_an_empty_domain():
    org = make_org()
    source = _website(org)

    with pytest.raises(IntegrityError), transaction.atomic():
        _row_model().objects.create(organisation=org, source=source, domain="")


# --- gaps: malformed input, anonymous callers, restart, no re-check ---------------------


@pytest.mark.django_db
def test_start_refuses_a_malformed_domain_name():
    org = make_org()
    source = _website(org)

    response = _owner(org).post(
        _verifications_url(source), {"domain": "not a domain"}, format="json"
    )

    assert response.status_code == 400, response.content


@pytest.mark.django_db
def test_anonymous_callers_cannot_read_or_change_verifications(monkeypatch):
    from rest_framework.test import APIClient

    org = make_org()
    source = _website(org)
    fake = _patch_check(monkeypatch, FakeCheck(verified=True, reason="ok"))
    anonymous = APIClient()

    responses = (
        anonymous.get(_verifications_url(source)),
        anonymous.post(_verifications_url(source), {"domain": SITE}, format="json"),
        anonymous.post(_check_url(source), {"domain": SITE}, format="json"),
    )

    for response in responses:
        assert response.status_code in {401, 403}, response.content
    assert fake.calls == []
    assert _row_model().objects.count() == 0


@pytest.mark.django_db
def test_restarting_after_some_checks_resets_the_attempts_and_issues_a_new_token(monkeypatch):
    org = make_org()
    source = _website(org)
    client = _owner(org)
    first = client.post(_verifications_url(source), {"domain": SITE}, format="json").json()
    _patch_check(monkeypatch, FakeCheck(verified=False, reason="mismatch"))
    for _ in range(3):
        client.post(_check_url(source), {"domain": SITE}, format="json")
    assert _row(source).attempts == 3

    restarted = client.post(_verifications_url(source), {"domain": SITE}, format="json")

    assert restarted.status_code == 201, restarted.content
    row = _row(source)
    assert row.attempts == 0
    assert row.token != first["token"]
    assert row.token == restarted.json()["token"]


@pytest.mark.django_db
def test_a_verified_domain_is_not_rechecked_and_stays_verified_after_its_token_expires(
    monkeypatch,
):
    org = make_org()
    source = _website(org)
    client = _owner(org)
    client.post(_verifications_url(source), {"domain": SITE}, format="json")
    fake = _patch_check(monkeypatch, FakeCheck(verified=True, reason="ok"))
    client.post(_check_url(source), {"domain": SITE}, format="json")
    assert len(fake.calls) == 1

    later = client.post(_check_url(source), {"domain": SITE}, format="json")
    assert later.status_code == 200, later.content
    assert later.json()["verified"] is True
    assert len(fake.calls) == 1

    _row_model().objects.filter(source=source, domain=SITE).update(
        expires_at=timezone.now() - timedelta(days=1)
    )
    status = client.get(_verifications_url(source))
    assert status.status_code == 200, status.content
    assert status.json()[0]["verified"] is True
