"""Task 5.09 (internal part) — HMAC-signed agent sink endpoints (RED first).

POST /api/v1/internal/agent/tickets/    real sink for `create_support_ticket` (Phase 8, 8.08)
POST /api/v1/internal/agent/approvals/  real sink for blocked write tools (Phase 8, 8.10)

The integration status lookup in the phase plan is already served by the real 8.09
endpoint (integrations/internal/organisations/{org}/resolve/{type}/); it is not duplicated.

- IS1: every request is verified (HMAC over method, path, timestamp, nonce and body
  digest; stale, future, tampered, replayed and unsigned requests are refused; fail
  closed with no token or no nonce store) before any database read. A browser
  session is not enough.
- IS2: the organisation comes from the signed body and everything else is looked
  up inside it. An unknown organisation, an unknown conversation and another
  organisation's conversation are the same 404 (no existence oracle).
- IS3: tickets are always source `ai`, at most one open per conversation
  (idempotent: 201 created, 200 existing), priority never `urgent`, and capped per
  organisation per hour (429). The audit event holds ids, category and priority,
  never the summary.
- IS4: approval requests store the digest only; the operation summary is written by
  the server (never the model); one pending request per conversation, tool and digest.
- IS5: unknown body fields are refused (400); nothing secret is echoed.
"""

import hashlib
import hmac
import json
import time
import uuid
from datetime import timedelta

import pytest
from django.apps import apps
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from core import internal_auth
from core.tests.api_test_helpers import (
    acting_as,
    make_org,
    make_owner,
    signed_in_client,
)
from core.tests.factories import make_conversation
from support.models import ApprovalRequest, HumanEscalation, SupportTicket

pytestmark = pytest.mark.django_db

TOKEN = "sink-internal-token-0123456789"  # noqa: S105 - test fixture
TICKETS = "/api/v1/internal/agent/tickets/"
APPROVALS = "/api/v1/internal/agent/approvals/"
DIGEST = "e" * 64


class FakeNonceStore:
    def __init__(self):
        self.seen = set()

    def set(self, key, value, ex=None, nx=False):
        if nx and key in self.seen:
            return None
        self.seen.add(key)
        return True


class BrokenNonceStore:
    def set(self, *args, **kwargs):
        raise ConnectionError("redis is down")


@pytest.fixture(autouse=True)
def _internal_settings(monkeypatch):
    store = FakeNonceStore()
    monkeypatch.setattr(internal_auth, "nonce_client", lambda: store)
    with override_settings(
        AI_INTERNAL_TOKEN=TOKEN,
        KNOWLEDGE_INTERNAL_MAX_AGE_SECONDS=300,
        AGENT_TICKET_HOURLY_CAP=60,
    ):
        yield


def _signed(path, body, *, token=TOKEN, nonce=None, ts=None):
    ts = int(time.time()) if ts is None else ts
    nonce = nonce or uuid.uuid4().hex
    digest = hashlib.sha256(body).hexdigest()
    canonical = f"POST.{path}.{ts}.{nonce}.{digest}".encode()
    return {
        "HTTP_X_SHARPPACE_TIMESTAMP": str(ts),
        "HTTP_X_SHARPPACE_NONCE": nonce,
        "HTTP_X_SHARPPACE_SIGNATURE": hmac.new(
            token.encode(), canonical, hashlib.sha256
        ).hexdigest(),
    }


def _post(path, payload, *, signed_body=None, **signing):
    raw = json.dumps(payload).encode()
    headers = _signed(path, raw if signed_body is None else signed_body, **signing)
    return APIClient().post(path, data=raw, content_type="application/json", **headers)


def _ticket_body(org, conversation, **extra):
    return {
        "organisation_id": str(org.public_id),
        "conversation_id": str(conversation.public_id),
        "category": "delivery",
        "priority": "normal",
        "summary": "Customer asks where the parcel is",
        "correlation_id": "corr-1",
    } | extra


def _approval_body(org, conversation, **extra):
    return {
        "organisation_id": str(org.public_id),
        "conversation_id": str(conversation.public_id),
        "tool_name": "update_order",
        "risk": "write",
        "reason": "approval_required",
        "correlation_id": "corr-1",
        "call_id": "call_1",
        "args_sha256": DIGEST,
    } | extra


def _events(event_type):
    return list(apps.get_model("audit", "DomainAuditEvent").objects.filter(event_type=event_type))


# ============================ authentication (IS1) ==============================


@pytest.mark.parametrize("path", [TICKETS, APPROVALS])
class TestSigning:
    def _payload(self, path):
        org = make_org()
        conversation = make_conversation(org)
        build = _ticket_body if path == TICKETS else _approval_body
        return build(org, conversation)

    def test_a_signed_request_is_accepted(self, path):
        assert _post(path, self._payload(path)).status_code in (200, 201)

    def test_unsigned_request_is_refused_before_any_write(self, path):
        response = APIClient().post(
            path, data=json.dumps(self._payload(path)), content_type="application/json"
        )
        assert response.status_code == 403
        assert SupportTicket.objects.count() == 0 and ApprovalRequest.objects.count() == 0

    def test_wrong_token_is_refused(self, path):
        assert _post(path, self._payload(path), token="another-token-0123456789").status_code == 403  # noqa: S106 - test fixture

    def test_stale_and_future_timestamps_are_refused(self, path):
        payload = self._payload(path)
        assert _post(path, payload, ts=int(time.time()) - 10_000).status_code == 403
        assert _post(path, payload, ts=int(time.time()) + 100).status_code == 403

    def test_replayed_request_is_refused(self, path):
        payload = self._payload(path)
        raw = json.dumps(payload).encode()
        headers = _signed(path, raw, nonce="replay-1")
        client = APIClient()
        assert client.post(
            path, data=raw, content_type="application/json", **headers
        ).status_code in (
            200,
            201,
        )
        assert (
            client.post(path, data=raw, content_type="application/json", **headers).status_code
            == 403
        )

    def test_tampered_body_is_refused(self, path):
        payload = self._payload(path)
        other = json.dumps(payload | {"organisation_id": str(uuid.uuid4())}).encode()
        assert _post(path, payload, signed_body=other).status_code == 403
        assert SupportTicket.objects.count() == 0 and ApprovalRequest.objects.count() == 0

    def test_a_signature_for_another_path_is_refused(self, path):
        payload = self._payload(path)
        other = APPROVALS if path == TICKETS else TICKETS
        raw = json.dumps(payload).encode()
        headers = _signed(other, raw)
        response = APIClient().post(path, data=raw, content_type="application/json", **headers)
        assert response.status_code == 403

    def test_a_browser_session_is_not_enough(self, path):
        org = make_org()
        owner = make_owner(org, "owner@example.com")
        client = acting_as(signed_in_client(owner.user), org)
        response = client.post(path, self._payload(path), format="json")
        assert response.status_code == 403

    def test_fails_closed_when_the_token_is_unset(self, path):
        with override_settings(AI_INTERNAL_TOKEN=""):
            assert _post(path, self._payload(path)).status_code == 403

    def test_fails_closed_when_the_nonce_store_is_down(self, path, monkeypatch):
        monkeypatch.setattr(internal_auth, "nonce_client", lambda: BrokenNonceStore())
        assert _post(path, self._payload(path)).status_code == 403
        assert SupportTicket.objects.count() == 0 and ApprovalRequest.objects.count() == 0

    @pytest.mark.parametrize("method", ["get", "put", "patch", "delete"])
    def test_only_post_is_allowed(self, path, method):
        response = getattr(APIClient(), method)(path)
        assert response.status_code in (403, 405)


# ============================ tickets (IS2, IS3) =================================


def test_creates_an_open_ai_ticket_for_the_conversation():
    org = make_org()
    conversation = make_conversation(org)
    response = _post(TICKETS, _ticket_body(org, conversation))
    assert response.status_code == 201
    body = response.json()
    assert set(body) == {"ticket_id", "organisation_id", "conversation_id", "status", "created"}
    assert body["created"] is True and body["status"] == "open"
    assert body["organisation_id"] == str(org.public_id)
    assert body["conversation_id"] == str(conversation.public_id)
    ticket = SupportTicket.objects.get()
    assert str(ticket.public_id) == body["ticket_id"]
    assert (ticket.source, ticket.status, ticket.priority) == ("ai", "open", "normal")
    assert ticket.category == "delivery"
    assert ticket.customer_id == conversation.customer_id
    assert ticket.organisation_id == org.pk and ticket.assigned_to_id is None


def test_a_second_call_returns_the_open_ticket_unchanged():
    org = make_org()
    conversation = make_conversation(org)
    first = _post(TICKETS, _ticket_body(org, conversation))
    again = _post(TICKETS, _ticket_body(org, conversation, summary="A different summary"))
    assert (first.status_code, again.status_code) == (201, 200)
    assert again.json()["ticket_id"] == first.json()["ticket_id"]
    assert again.json()["created"] is False
    assert SupportTicket.objects.count() == 1
    assert SupportTicket.objects.get().summary == "Customer asks where the parcel is"
    assert len(_events("ticket.created")) == 1


def test_the_audit_event_holds_ids_category_and_priority_never_the_summary():
    org = make_org()
    conversation = make_conversation(org)
    _post(TICKETS, _ticket_body(org, conversation, priority="high"))
    [event] = _events("ticket.created")
    assert event.actor_type == "agent"
    assert event.organisation_id == org.pk
    assert event.actor_membership_id is None
    assert event.redacted_payload == {
        "ticket_number": 1,
        "source": "ai",
        "category": "delivery",
        "priority": "high",
        "correlation_id": "corr-1",
    }
    assert "parcel" not in json.dumps(event.redacted_payload)


@pytest.mark.parametrize("kind", ["unknown_org", "unknown_conversation", "foreign_conversation"])
def test_unknown_and_foreign_references_are_the_same_404(kind):
    org = make_org()
    other = make_org()
    conversation = make_conversation(org)
    body = _ticket_body(org, conversation)
    if kind == "unknown_org":
        body["organisation_id"] = str(uuid.uuid4())
    elif kind == "unknown_conversation":
        body["conversation_id"] = str(uuid.uuid4())
    else:
        body["conversation_id"] = str(make_conversation(other).public_id)
    response = _post(TICKETS, body)
    assert response.status_code == 404
    assert SupportTicket.objects.count() == 0
    baseline = _post(
        TICKETS, _ticket_body(org, conversation) | {"conversation_id": str(uuid.uuid4())}
    )
    assert response.json() == baseline.json()


@pytest.mark.parametrize(
    "change",
    [
        {"category": "refund"},
        {"category": ""},
        {"priority": "urgent"},
        {"priority": "critical"},
        {"summary": ""},
        {"summary": "   "},
        {"summary": "x" * 501},
        {"correlation_id": ""},
        {"correlation_id": "bad id!"},
        {"correlation_id": "x" * 65},
        {"conversation_id": "not-a-uuid"},
        {"organisation_id": "not-a-uuid"},
        {"assigned_to": str(uuid.uuid4())},
        {"source": "staff"},
        {"status": "closed"},
    ],
)
def test_invalid_or_extra_fields_are_400(change):
    org = make_org()
    conversation = make_conversation(org)
    assert _post(TICKETS, _ticket_body(org, conversation, **change)).status_code == 400
    assert SupportTicket.objects.count() == 0


@pytest.mark.parametrize(
    "missing", ["organisation_id", "conversation_id", "category", "summary", "correlation_id"]
)
def test_missing_required_fields_are_400(missing):
    org = make_org()
    body = _ticket_body(org, make_conversation(org))
    del body[missing]
    assert _post(TICKETS, body).status_code == 400


def test_priority_defaults_to_normal():
    org = make_org()
    body = _ticket_body(org, make_conversation(org))
    del body["priority"]
    assert _post(TICKETS, body).status_code == 201
    assert SupportTicket.objects.get().priority == "normal"


def test_a_malformed_json_body_is_400():
    path = TICKETS
    raw = b"{not json"
    response = APIClient().post(
        path, data=raw, content_type="application/json", **_signed(path, raw)
    )
    assert response.status_code == 400


def test_per_organisation_hourly_cap_returns_429_but_existing_tickets_still_resolve():
    org = make_org()
    other = make_org()
    with override_settings(AGENT_TICKET_HOURLY_CAP=2):
        first, second, third = (make_conversation(org) for _ in range(3))
        assert _post(TICKETS, _ticket_body(org, first)).status_code == 201
        assert _post(TICKETS, _ticket_body(org, second)).status_code == 201
        refused = _post(TICKETS, _ticket_body(org, third))
        assert refused.status_code == 429
        assert SupportTicket.objects.filter(organisation=org).count() == 2
        # an idempotent replay is not a new ticket, so the cap does not block it
        assert _post(TICKETS, _ticket_body(org, first)).status_code == 200
        # another organisation has its own budget
        assert _post(TICKETS, _ticket_body(other, make_conversation(other))).status_code == 201


def test_tickets_older_than_an_hour_and_staff_tickets_do_not_count_towards_the_cap():
    org = make_org()
    with override_settings(AGENT_TICKET_HOURLY_CAP=1):
        old_conversation = make_conversation(org)
        assert _post(TICKETS, _ticket_body(org, old_conversation)).status_code == 201
        SupportTicket.objects.update(created_at=timezone.now() - timedelta(hours=2))
        assert _post(TICKETS, _ticket_body(org, make_conversation(org))).status_code == 201
        staff_conversation = make_conversation(org)
        SupportTicket.objects.create(
            organisation=org,
            customer=staff_conversation.customer,
            conversation=staff_conversation,
            ticket_number=99,
            source="staff",
            summary="staff made",
        )
        assert _post(TICKETS, _ticket_body(org, make_conversation(org))).status_code == 429


def test_ticket_numbers_are_sequential_per_organisation():
    org = make_org()
    for _ in range(3):
        _post(TICKETS, _ticket_body(org, make_conversation(org)))
    assert sorted(SupportTicket.objects.values_list("ticket_number", flat=True)) == [1, 2, 3]


# ============================ approvals (IS2, IS4) ===============================


def test_records_a_pending_approval_and_escalates_the_conversation():
    org = make_org()
    conversation = make_conversation(org)
    response = _post(APPROVALS, _approval_body(org, conversation))
    assert response.status_code == 201
    body = response.json()
    assert set(body) == {"request_id", "organisation_id", "status"}
    assert body["status"] == "pending"
    assert body["organisation_id"] == str(org.public_id)
    approval = ApprovalRequest.objects.get()
    assert str(approval.public_id) == body["request_id"]
    assert (approval.tool_name, approval.args_sha256, approval.status) == (
        "update_order",
        DIGEST,
        "pending",
    )
    conversation.refresh_from_db()
    assert conversation.status == "escalated" and conversation.ai_paused is True
    escalation = HumanEscalation.objects.get()
    assert (escalation.reason, escalation.priority) == ("approval_required", "high")
    assert approval.escalation_id == escalation.pk


def test_the_operation_summary_is_written_by_the_server_not_the_caller():
    org = make_org()
    conversation = make_conversation(org)
    _post(APPROVALS, _approval_body(org, conversation))
    summary = ApprovalRequest.objects.get().operation_summary
    assert "update_order" in summary
    assert len(summary) <= 500


def test_a_repeat_returns_the_same_pending_request():
    org = make_org()
    conversation = make_conversation(org)
    first = _post(APPROVALS, _approval_body(org, conversation))
    again = _post(APPROVALS, _approval_body(org, conversation, call_id="call_2"))
    assert (first.status_code, again.status_code) == (201, 200)
    assert again.json()["request_id"] == first.json()["request_id"]
    assert ApprovalRequest.objects.count() == 1
    assert HumanEscalation.objects.count() == 1


def test_a_different_digest_is_a_separate_request_on_the_same_escalation():
    org = make_org()
    conversation = make_conversation(org)
    _post(APPROVALS, _approval_body(org, conversation))
    _post(APPROVALS, _approval_body(org, conversation, args_sha256="f" * 64))
    assert ApprovalRequest.objects.count() == 2
    assert HumanEscalation.objects.count() == 1


def test_the_request_is_audited_without_arguments():
    org = make_org()
    _post(APPROVALS, _approval_body(org, make_conversation(org)))
    [event] = _events("approval.requested")
    assert event.organisation_id == org.pk
    assert DIGEST not in json.dumps(event.redacted_payload)


@pytest.mark.parametrize("kind", ["unknown_org", "unknown_conversation", "foreign_conversation"])
def test_approval_unknown_and_foreign_references_are_the_same_404(kind):
    org = make_org()
    other = make_org()
    conversation = make_conversation(org)
    body = _approval_body(org, conversation)
    if kind == "unknown_org":
        body["organisation_id"] = str(uuid.uuid4())
    elif kind == "unknown_conversation":
        body["conversation_id"] = str(uuid.uuid4())
    else:
        body["conversation_id"] = str(make_conversation(other).public_id)
    response = _post(APPROVALS, body)
    assert response.status_code == 404
    assert ApprovalRequest.objects.count() == 0
    assert HumanEscalation.objects.count() == 0


@pytest.mark.parametrize(
    "change",
    [
        {"tool_name": "Update Order"},
        {"tool_name": ""},
        {"tool_name": "x" * 65},
        {"risk": "read"},
        {"risk": "internal_write"},
        {"risk": "bogus"},
        {"reason": "bogus"},
        {"args_sha256": "short"},
        {"args_sha256": "E" * 64},
        {"args_sha256": "g" * 64},
        {"correlation_id": "bad id!"},
        {"call_id": ""},
        {"call_id": "x" * 129},
        {"arguments": {"order": 1}},
        {"operation_summary": "from the model"},
        {"conversation_id": "not-a-uuid"},
    ],
)
def test_approval_invalid_or_extra_fields_are_400(change):
    org = make_org()
    conversation = make_conversation(org)
    assert _post(APPROVALS, _approval_body(org, conversation, **change)).status_code == 400
    assert ApprovalRequest.objects.count() == 0
    conversation.refresh_from_db()
    assert conversation.status == "open_ai"


@pytest.mark.parametrize("reason", ["approval_required", "unsafe_operation"])
@pytest.mark.parametrize("risk", ["write", "destructive"])
def test_both_agent_reasons_and_risks_are_accepted(reason, risk):
    org = make_org()
    body = _approval_body(org, make_conversation(org), reason=reason, risk=risk)
    assert _post(APPROVALS, body).status_code == 201


def test_approval_missing_fields_are_400():
    org = make_org()
    for missing in ("organisation_id", "conversation_id", "tool_name", "args_sha256", "reason"):
        body = _approval_body(org, make_conversation(org))
        del body[missing]
        assert _post(APPROVALS, body).status_code == 400


def test_an_approval_does_not_execute_or_change_anything_else():
    org = make_org()
    conversation = make_conversation(org)
    _post(APPROVALS, _approval_body(org, conversation))
    assert SupportTicket.objects.count() == 0
    assert ApprovalRequest.objects.get().decided_by_id is None
