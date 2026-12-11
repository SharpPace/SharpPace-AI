"""Task 5.09 (staff part) — escalation and approval APIs (RED first).

Keys follow the owner's decision of 2026-12-11 (existing catalogue keys only):
view = escalations.view; assign and priority and manual create = escalations.assign;
start, resolve, reopen and approval decisions = escalations.resolve.

- EA1: tenant scope then RBAC scope; assigned scope sees escalations assigned to
  the member, and approvals whose escalation is assigned to the member; anything
  else, and any other tenant, is 404.
- EA2: POST creates (201) or returns the active one unchanged (200) for a
  conversation of the organisation; only staff-selectable triggers are accepted.
- EA3: PATCH takes exactly one of assigned_to, priority, status (in_progress,
  resolved, reopened), plus an optional bounded note. Illegal moves are 409.
- EA4: approvals are read-only except `decide`, which only records the decision
  (it never runs a tool and never moves the escalation or conversation).
- EA5: no response ever carries a secret or raw tool arguments (only the digest).
"""

from datetime import timedelta

import pytest
from django.apps import apps
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient

from core.tests.api_test_helpers import (
    APPROVALS_URL,
    ESCALATIONS_URL,
    acting_as,
    approval_url,
    escalation_url,
    make_org,
    make_owner,
    make_staff,
    signed_in_client,
)
from core.tests.factories import make_conversation
from support.models import ApprovalRequest, HumanEscalation
from support.workflows import open_escalation, record_approval_request

DIGEST = "a" * 64


def _client(member, org):
    return acting_as(signed_in_client(member.user), org)


def _escalate(org, trigger="uncertain", **extra):
    conversation = make_conversation(org)
    escalation, _ = open_escalation(conversation, trigger=trigger, **extra)
    return escalation


def _approval(org, tool="update_order", digest=DIGEST):
    conversation = make_conversation(org)
    approval, _ = record_approval_request(
        conversation, tool_name=tool, operation_summary="Change the address", args_sha256=digest
    )
    return approval


def _fresh(obj):
    return type(obj).objects.get(pk=obj.pk)


def _events(event_type):
    return list(apps.get_model("audit", "DomainAuditEvent").objects.filter(event_type=event_type))


def _patch(client, escalation, **body):
    return client.patch(escalation_url(escalation.public_id), body, format="json")


def _decide(client, approval, **body):
    return client.post(approval_url(approval.public_id, "decide/"), body, format="json")


# ===================== escalations: auth, RBAC, tenant ========================


@pytest.mark.django_db
def test_anonymous_is_refused_everywhere():
    for url in (ESCALATIONS_URL, APPROVALS_URL):
        assert APIClient().get(url).status_code in (401, 403)
    assert APIClient().post(ESCALATIONS_URL, {}, format="json").status_code in (401, 403)


@pytest.mark.django_db
def test_each_escalation_operation_needs_its_own_key():
    org = make_org()
    escalation = _escalate(org)
    target = make_staff(org, "t@example.com")
    nobody = make_staff(org, "n@example.com")
    viewer = make_staff(org, "v@example.com", "escalations.view")
    resolver = make_staff(org, "r@example.com", "escalations.resolve")
    assigner = make_staff(org, "a@example.com", "escalations.assign")
    assert _client(nobody, org).get(ESCALATIONS_URL).status_code == 403
    assert _client(viewer, org).get(ESCALATIONS_URL).status_code == 200
    viewer_client, resolver_client = _client(viewer, org), _client(resolver, org)
    # assign / priority need escalations.assign
    for body in ({"assigned_to": str(target.public_id)}, {"priority": "high"}):
        assert _patch(viewer_client, escalation, **body).status_code == 403
        assert _patch(resolver_client, escalation, **body).status_code == 403
    # status moves need escalations.resolve
    assert _patch(_client(assigner, org), escalation, status="resolved").status_code == 403
    assert _fresh(escalation).status == "open"
    assert _fresh(escalation).priority == "normal"


@pytest.mark.django_db
def test_another_tenants_escalation_is_404_and_unchanged():
    org = make_org(name="Own", slug="own-co")
    other = make_org(name="Other", slug="other-co")
    owner = make_owner(org, "owner@example.com")
    theirs = _escalate(other)
    client = _client(owner, org)
    assert client.get(escalation_url(theirs.public_id)).status_code == 404
    assert _patch(client, theirs, status="resolved").status_code == 404
    assert _patch(client, theirs, priority="urgent").status_code == 404
    assert _fresh(theirs).status == "open"
    assert client.get(ESCALATIONS_URL).json()["results"] == []


@pytest.mark.django_db
def test_assigned_scope_sees_only_its_own_escalations():
    org = make_org()
    agent = make_staff(
        org, "agent@example.com", "escalations.view", "escalations.resolve", scope="assigned"
    )
    other = make_staff(org, "other@example.com")
    mine = _escalate(org)
    theirs = _escalate(org)
    loose = _escalate(org)
    HumanEscalation.objects.filter(pk=mine.pk).update(assigned_to=agent, status="assigned")
    HumanEscalation.objects.filter(pk=theirs.pk).update(assigned_to=other, status="assigned")
    client = _client(agent, org)
    ids = [e["escalation_id"] for e in client.get(ESCALATIONS_URL).json()["results"]]
    assert ids == [str(mine.public_id)]
    assert client.get(escalation_url(mine.public_id)).status_code == 200
    for hidden in (theirs, loose):
        assert client.get(escalation_url(hidden.public_id)).status_code == 404
        assert _patch(client, hidden, status="resolved").status_code == 404
        assert _fresh(hidden).status != "resolved"


# ===================== escalations: list / retrieve ===========================


@pytest.mark.django_db
def test_list_shape_and_pagination():
    org = make_org()
    viewer = make_staff(org, "v@example.com", "escalations.view")
    escalation = _escalate(org, "policy_dispute", root_execution_id="exec-1")
    body = _client(viewer, org).get(ESCALATIONS_URL).json()
    assert set(body) >= {"count", "next", "previous", "results"}
    [item] = body["results"]
    assert set(item) == {
        "escalation_id",
        "conversation_id",
        "ticket_id",
        "reason",
        "priority",
        "status",
        "assigned_to",
        "context_summary",
        "history",
        "created_at",
        "updated_at",
        "resolved_at",
    }
    assert item["escalation_id"] == str(escalation.public_id)
    assert item["conversation_id"] == str(escalation.conversation.public_id)
    assert (item["reason"], item["priority"], item["status"]) == ("sensitive", "high", "open")
    assert item["ticket_id"] is None and item["assigned_to"] is None
    assert isinstance(item["history"], list)
    assert "id" not in item and "organisation" not in item


@pytest.mark.django_db
def test_list_filters():
    org = make_org()
    viewer = make_staff(org, "v@example.com", "escalations.view")
    staff = make_staff(org, "s@example.com")
    low = _escalate(org, "uncertain")
    high = _escalate(org, "sensitive")
    done = _escalate(org, "customer_request")
    HumanEscalation.objects.filter(pk=high.pk).update(assigned_to=staff, status="assigned")
    HumanEscalation.objects.filter(pk=done.pk).update(status="resolved", resolved_at=timezone.now())
    client = _client(viewer, org)

    def ids(**params):
        return {e["escalation_id"] for e in client.get(ESCALATIONS_URL, params).json()["results"]}

    assert ids(status="resolved") == {str(done.public_id)}
    assert ids(priority="high") == {str(high.public_id)}
    assert ids(reason="customer_request") == {str(done.public_id)}
    assert ids(assigned=str(staff.public_id)) == {str(high.public_id)}
    assert ids(assigned="unassigned") == {str(low.public_id), str(done.public_id)}
    assert ids(active="true") == {str(low.public_id), str(high.public_id)}
    assert ids(active="false") == {str(done.public_id)}
    assert ids(conversation_id=str(low.conversation.public_id)) == {str(low.public_id)}


@pytest.mark.django_db
@pytest.mark.parametrize(
    "params",
    [
        {"status": "bogus"},
        {"priority": "bogus"},
        {"reason": "bogus"},
        {"active": "maybe"},
        {"assigned": "nobody"},
        {"conversation_id": "x"},
    ],
)
def test_bad_filter_values_are_400(params):
    org = make_org()
    viewer = make_staff(org, "v@example.com", "escalations.view")
    assert _client(viewer, org).get(ESCALATIONS_URL, params).status_code == 400


@pytest.mark.django_db
def test_list_query_count_does_not_grow_with_rows():
    org = make_org()
    viewer = make_staff(org, "v@example.com", "escalations.view")
    client = _client(viewer, org)
    for _ in range(2):
        _escalate(org)
    with CaptureQueriesContext(connection) as small:
        client.get(ESCALATIONS_URL)
    for _ in range(8):
        _escalate(org)
    with CaptureQueriesContext(connection) as large:
        client.get(ESCALATIONS_URL)
    assert len(large) == len(small)


@pytest.mark.django_db
def test_retrieve_returns_history():
    org = make_org()
    viewer = make_staff(org, "v@example.com", "escalations.view")
    escalation = _escalate(org)
    body = _client(viewer, org).get(escalation_url(escalation.public_id)).json()
    assert body["history"][0]["to"] == "open"
    assert body["history"][0]["by"] is None


# ===================== escalations: create ====================================


def _create(client, **body):
    return client.post(ESCALATIONS_URL, body, format="json")


@pytest.mark.django_db
def test_create_escalates_the_conversation_and_is_idempotent():
    org = make_org()
    manager = make_staff(org, "m@example.com", "escalations.assign")
    conversation = make_conversation(org)
    client = _client(manager, org)
    first = _create(client, conversation_id=str(conversation.public_id), trigger="customer_request")
    again = _create(client, conversation_id=str(conversation.public_id), trigger="sensitive")
    assert (first.status_code, again.status_code) == (201, 200)
    assert again.json()["escalation_id"] == first.json()["escalation_id"]
    assert first.json()["reason"] == "customer_request"
    assert _fresh(conversation).status == "escalated"
    assert HumanEscalation.objects.filter(conversation=conversation).count() == 1
    assert len(_events("escalation.created")) == 1


@pytest.mark.django_db
def test_create_accepts_a_higher_priority_and_a_note():
    org = make_org()
    manager = make_staff(org, "m@example.com", "escalations.assign")
    conversation = make_conversation(org)
    response = _create(
        _client(manager, org),
        conversation_id=str(conversation.public_id),
        trigger="uncertain",
        priority="urgent",
        note="Customer is upset",
    )
    assert response.status_code == 201
    assert response.json()["priority"] == "urgent"


@pytest.mark.django_db
def test_create_requires_escalations_assign():
    org = make_org()
    resolver = make_staff(org, "r@example.com", "escalations.resolve", "escalations.view")
    conversation = make_conversation(org)
    response = _create(
        _client(resolver, org), conversation_id=str(conversation.public_id), trigger="uncertain"
    )
    assert response.status_code == 403
    assert _fresh(conversation).status == "open_ai"


@pytest.mark.django_db
@pytest.mark.parametrize(
    "body",
    [
        {},
        {"trigger": "uncertain"},
        {"conversation_id": "{c}"},
        {"conversation_id": "not-a-uuid", "trigger": "uncertain"},
        {"conversation_id": "{c}", "trigger": "bogus"},
        {"conversation_id": "{c}", "trigger": "tool_failure"},
        {"conversation_id": "{c}", "trigger": "uncertain", "priority": "bogus"},
        {"conversation_id": "{c}", "trigger": "uncertain", "note": "n" * 501},
    ],
)
def test_create_validates_input(body):
    org = make_org()
    manager = make_staff(org, "m@example.com", "escalations.assign")
    conversation = make_conversation(org)
    body = {k: (str(conversation.public_id) if v == "{c}" else v) for k, v in body.items()}
    assert _create(_client(manager, org), **body).status_code == 400
    assert _fresh(conversation).status == "open_ai"


@pytest.mark.django_db
def test_create_for_a_foreign_or_unknown_conversation_is_400():
    org = make_org(name="Own", slug="own-co")
    other = make_org(name="Other", slug="other-co")
    manager = make_staff(org, "m@example.com", "escalations.assign")
    theirs = make_conversation(other)
    for target in (str(theirs.public_id), "00000000-0000-4000-8000-000000000000"):
        response = _create(_client(manager, org), conversation_id=target, trigger="uncertain")
        assert response.status_code == 400
    assert _fresh(theirs).status == "open_ai"
    assert HumanEscalation.objects.count() == 0


# ===================== escalations: PATCH =====================================


@pytest.mark.django_db
@pytest.mark.parametrize(
    "body",
    [
        {},
        {"note": "only a note"},
        {"priority": "high", "status": "resolved"},
        {"assigned_to": None},
        {"status": "open"},
        {"status": "assigned"},
        {"status": "bogus"},
        {"priority": "bogus"},
        {"assigned_to": "not-a-uuid"},
        {"priority": "high", "note": "n" * 501},
    ],
)
def test_patch_needs_exactly_one_valid_operation(body):
    org = make_org()
    owner = make_owner(org, "owner@example.com")
    escalation = _escalate(org)
    assert _patch(_client(owner, org), escalation, **body).status_code == 400
    assert _fresh(escalation).status == "open"
    assert _fresh(escalation).priority == "normal"


@pytest.mark.django_db
def test_assign_then_start_then_resolve():
    org = make_org()
    owner = make_owner(org, "owner@example.com")
    worker = make_staff(org, "w@example.com")
    escalation = _escalate(org)
    client = _client(owner, org)
    assigned = _patch(client, escalation, assigned_to=str(worker.public_id), note="Yours")
    assert assigned.status_code == 200
    assert (assigned.json()["status"], assigned.json()["assigned_to"]) == (
        "assigned",
        str(worker.public_id),
    )
    started = _patch(client, escalation, status="in_progress")
    assert started.json()["status"] == "in_progress"
    assert _fresh(escalation.conversation).status == "human_active"
    resolved = _patch(client, escalation, status="resolved", note="Done")
    assert resolved.status_code == 200
    body = resolved.json()
    assert body["status"] == "resolved" and body["resolved_at"] is not None
    assert [h["to"] for h in body["history"]] == ["open", "assigned", "in_progress", "resolved"]
    assert _fresh(escalation.conversation).status == "resolved"


@pytest.mark.django_db
def test_priority_change_and_reopen():
    org = make_org()
    owner = make_owner(org, "owner@example.com")
    escalation = _escalate(org)
    client = _client(owner, org)
    assert _patch(client, escalation, priority="urgent").json()["priority"] == "urgent"
    _patch(client, escalation, status="resolved")
    reopened = _patch(client, escalation, status="reopened")
    assert reopened.status_code == 200
    assert reopened.json()["status"] == "reopened"
    assert _fresh(escalation.conversation).status in ("escalated", "human_active")


@pytest.mark.django_db
def test_history_records_the_actor():
    org = make_org()
    owner = make_owner(org, "owner@example.com")
    escalation = _escalate(org)
    body = _patch(_client(owner, org), escalation, status="resolved", note="Done").json()
    assert body["history"][-1]["by"] == str(owner.public_id)
    assert body["history"][-1]["note"] == "Done"


@pytest.mark.django_db
def test_illegal_moves_are_409():
    org = make_org()
    owner = make_owner(org, "owner@example.com")
    client = _client(owner, org)
    fresh = _escalate(org)
    assert _patch(client, fresh, status="in_progress").status_code == 409  # not assigned yet
    assert _patch(client, fresh, status="reopened").status_code == 409  # not resolved
    _patch(client, fresh, status="resolved")
    assert _patch(client, fresh, status="resolved").status_code == 409
    assert _patch(client, fresh, priority="high").status_code == 409  # not active
    worker = make_staff(org, "w@example.com")
    assert _patch(client, fresh, assigned_to=str(worker.public_id)).status_code == 409


@pytest.mark.django_db
@pytest.mark.parametrize("kind", ["foreign", "inactive", "unknown"])
def test_assigning_a_bad_member_is_400(kind):
    org = make_org(name="Own", slug="own-co")
    other = make_org(name="Other", slug="other-co")
    owner = make_owner(org, "owner@example.com")
    escalation = _escalate(org)
    if kind == "foreign":
        target = str(make_staff(other, "f@example.com").public_id)
    elif kind == "inactive":
        member = make_staff(org, "g@example.com")
        type(member).objects.filter(pk=member.pk).update(status="suspended")
        target = str(member.public_id)
    else:
        target = "00000000-0000-4000-8000-000000000000"
    assert _patch(_client(owner, org), escalation, assigned_to=target).status_code == 400
    assert _fresh(escalation).assigned_to is None


# ===================== approvals ===============================================


@pytest.mark.django_db
def test_approvals_need_view_and_resolve_keys():
    org = make_org()
    approval = _approval(org)
    nobody = make_staff(org, "n@example.com")
    viewer = make_staff(org, "v@example.com", "escalations.view")
    resolver = make_staff(org, "r@example.com", "escalations.resolve")
    assert _client(nobody, org).get(APPROVALS_URL).status_code == 403
    assert _client(viewer, org).get(APPROVALS_URL).status_code == 200
    assert _decide(_client(viewer, org), approval, decision="approved").status_code == 403
    assert _decide(_client(resolver, org), approval, decision="approved").status_code == 200


@pytest.mark.django_db
def test_approval_shape_has_only_the_digest_not_arguments():
    org = make_org()
    viewer = make_staff(org, "v@example.com", "escalations.view")
    approval = _approval(org)
    [item] = _client(viewer, org).get(APPROVALS_URL).json()["results"]
    assert set(item) == {
        "approval_id",
        "conversation_id",
        "escalation_id",
        "tool_name",
        "operation_summary",
        "args_sha256",
        "status",
        "expires_at",
        "decided_at",
        "decided_by",
        "decision_notes",
        "created_at",
    }
    assert item["approval_id"] == str(approval.public_id)
    assert item["escalation_id"] == str(approval.escalation.public_id)
    assert item["status"] == "pending"
    assert item["decided_by"] is None


@pytest.mark.django_db
def test_approval_list_filters_and_tenant_isolation():
    org = make_org(name="Own", slug="own-co")
    other = make_org(name="Other", slug="other-co")
    viewer = make_staff(org, "v@example.com", "escalations.view")
    pending = _approval(org)
    expired = _approval(org, tool="cancel_order", digest="b" * 64)
    ApprovalRequest.objects.filter(pk=expired.pk).update(status="expired")
    theirs = _approval(other)
    client = _client(viewer, org)

    def ids(**params):
        return {a["approval_id"] for a in client.get(APPROVALS_URL, params).json()["results"]}

    assert ids() == {str(pending.public_id), str(expired.public_id)}
    assert ids(status="pending") == {str(pending.public_id)}
    assert ids(conversation_id=str(expired.conversation.public_id)) == {str(expired.public_id)}
    assert ids(escalation_id=str(pending.escalation.public_id)) == {str(pending.public_id)}
    assert client.get(approval_url(theirs.public_id)).status_code == 404
    assert client.get(APPROVALS_URL, {"status": "bogus"}).status_code == 400
    assert client.get(APPROVALS_URL, {"conversation_id": "x"}).status_code == 400


@pytest.mark.django_db
def test_assigned_scope_sees_approvals_of_its_escalations_only():
    org = make_org()
    agent = make_staff(
        org, "agent@example.com", "escalations.view", "escalations.resolve", scope="assigned"
    )
    mine = _approval(org)
    theirs = _approval(org, tool="cancel_order", digest="c" * 64)
    HumanEscalation.objects.filter(pk=mine.escalation_id).update(
        assigned_to=agent, status="assigned"
    )
    client = _client(agent, org)
    ids = [a["approval_id"] for a in client.get(APPROVALS_URL).json()["results"]]
    assert ids == [str(mine.public_id)]
    assert client.get(approval_url(theirs.public_id)).status_code == 404
    assert _decide(client, theirs, decision="approved").status_code == 404
    assert _fresh(theirs).status == "pending"
    assert _decide(client, mine, decision="approved").status_code == 200


@pytest.mark.django_db
def test_decide_records_the_decision_only():
    org = make_org()
    owner = make_owner(org, "owner@example.com")
    approval = _approval(org)
    response = _decide(_client(owner, org), approval, decision="rejected", decision_notes="No")
    assert response.status_code == 200
    body = response.json()
    assert (body["status"], body["decided_by"], body["decision_notes"]) == (
        "rejected",
        str(owner.public_id),
        "No",
    )
    assert body["decided_at"] is not None
    assert _fresh(approval.escalation).status == "open"
    assert _fresh(approval.conversation).status == "escalated"
    [event] = _events("approval.rejected")
    assert event.actor_membership_id == owner.pk
    assert "No" not in str(event.redacted_payload.get("note", ""))


@pytest.mark.django_db
@pytest.mark.parametrize(
    "body",
    [
        {},
        {"decision": "maybe"},
        {"decision": "pending"},
        {"decision": "expired"},
        {"decision": "approved", "decision_notes": "n" * 501},
        {"decision": None},
    ],
)
def test_decide_validates_input(body):
    org = make_org()
    owner = make_owner(org, "owner@example.com")
    approval = _approval(org)
    assert _decide(_client(owner, org), approval, **body).status_code == 400
    assert _fresh(approval).status == "pending"


@pytest.mark.django_db
def test_decided_or_expired_requests_cannot_be_decided_again():
    org = make_org()
    owner = make_owner(org, "owner@example.com")
    client = _client(owner, org)
    decided = _approval(org)
    assert _decide(client, decided, decision="approved").status_code == 200
    assert _decide(client, decided, decision="rejected").status_code == 409
    assert _fresh(decided).status == "approved"
    late = _approval(org, tool="cancel_order", digest="d" * 64)
    ApprovalRequest.objects.filter(pk=late.pk).update(
        expires_at=timezone.now() - timedelta(hours=1)
    )
    assert _decide(client, late, decision="approved").status_code == 409
    assert _fresh(late).status == "expired"


@pytest.mark.django_db
def test_approvals_cannot_be_created_or_edited_through_the_api():
    org = make_org()
    owner = make_owner(org, "owner@example.com")
    approval = _approval(org)
    client = _client(owner, org)
    assert client.post(APPROVALS_URL, {}, format="json").status_code == 405
    assert (
        client.patch(
            approval_url(approval.public_id), {"status": "approved"}, format="json"
        ).status_code
        == 405
    )
    assert client.delete(approval_url(approval.public_id)).status_code == 405
    assert _fresh(approval).status == "pending"
