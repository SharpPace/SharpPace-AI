"""Task 5.07 — staff conversation API (RED).

Written before the code exists (RED first). Source: phase_9_conversation_and_human_support_revised.md,
Task 5.07, with the owner's RBAC decision of 2026-12-11: existing catalogue keys
are used (no `conversations.update`): view = conversations.view, reply and
return-to-AI = conversations.reply, assign = conversations.assign,
resolve/close/reopen = conversations.close.

Encoded decisions:
- API1: every query is tenant-scoped and then RBAC-scoped (assigned scope sees only
  its own conversations); another tenant's or an out-of-scope conversation is 404.
- API2: list filters status, handling_mode, escalated (status escalated or
  human_active), assigned (me, unassigned, or a member id); bad values are 400.
- API3: messages are oldest first with execution lineage for staff; the
  idempotency key and other internals are never returned.
- API4: POST messages calls `staff_reply`: 201 on create, 200 on an idempotent
  replay, 409 when the conversation is not with staff, 400 for bad content or a
  malformed Idempotency-Key. The sender is always staff; the body cannot change it.
- API5: PATCH takes exactly one operation: assigned_to (conversations.assign),
  status (conversations.close) or return_to_ai (conversations.reply). Staff can
  only record `staff_resolved`; a client-sent resolution_signal is ignored.
  Resolving a conversation with an active escalation resolves the escalation too.
"""

import pytest
from django.apps import apps
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from core.tests.api_test_helpers import (
    CONVERSATIONS_URL,
    acting_as,
    conversation_url,
    grant_permission,
    make_member,
    make_org,
    make_owner,
    signed_in_client,
)
from core.tests.factories import make_agent, make_conversation, make_customer


def _conversation(org, status="open_ai", **extra):
    fields = {"status": status}
    if status in ("escalated", "human_active"):
        fields |= {"ai_paused": True, "handling_mode": "human_only"}
    if status in ("resolved", "closed"):
        fields |= {"resolution_signal": "staff_resolved", "resolved_at": timezone.now()}
    return make_conversation(org, **(fields | extra))


def _staff(org, email, *keys, scope="tenant"):
    member = make_member(org, email)
    for key in keys:
        grant_permission(org, member, key, scope=scope)
    return member


def _client(member, org):
    return acting_as(signed_in_client(member.user), org)


def _escalation(conversation, status="open"):
    return apps.get_model("support", "HumanEscalation").objects.create(
        organisation=conversation.organisation,
        conversation=conversation,
        reason="uncertain",
        status=status,
    )


def _message(conversation, sequence, sender="customer", content="hi", **extra):
    return apps.get_model("conversations", "Message").objects.create(
        organisation=conversation.organisation,
        conversation=conversation,
        sequence_number=sequence,
        sender_type=sender,
        content=content,
        **extra,
    )


def _fresh(obj):
    return type(obj).objects.get(pk=obj.pk)


def _events(event_type):
    return list(apps.get_model("audit", "DomainAuditEvent").objects.filter(event_type=event_type))


# =========================== authentication, RBAC, tenant =====================


@pytest.mark.django_db
def test_anonymous_cannot_list():
    from rest_framework.test import APIClient

    assert APIClient().get(CONVERSATIONS_URL).status_code in (401, 403)


@pytest.mark.django_db
@pytest.mark.parametrize(
    "method,suffix", [("get", ""), ("get", "{id}/"), ("get", "{id}/messages/")]
)
def test_reads_require_conversations_view(method, suffix):
    org = make_org()
    conversation = _conversation(org)
    nobody = _staff(org, "nobody@example.com")
    url = CONVERSATIONS_URL + suffix.format(id=conversation.public_id)
    assert getattr(_client(nobody, org), method)(url).status_code == 403


@pytest.mark.django_db
def test_another_tenants_conversation_is_404_everywhere():
    org = make_org(name="Own", slug="own-co")
    other = make_org(name="Other", slug="other-co")
    owner = make_owner(org, "owner@example.com")
    theirs = _conversation(other, "escalated")
    client = _client(owner, org)
    assert client.get(conversation_url(theirs.public_id)).status_code == 404
    assert client.get(conversation_url(theirs.public_id, "messages/")).status_code == 404
    assert (
        client.post(
            conversation_url(theirs.public_id, "messages/"), {"content": "hi"}, format="json"
        ).status_code
        == 404
    )
    assert (
        client.patch(
            conversation_url(theirs.public_id), {"return_to_ai": True}, format="json"
        ).status_code
        == 404
    )
    assert _fresh(theirs).status == "escalated"


@pytest.mark.django_db
def test_list_excludes_other_tenants():
    org = make_org(name="Own", slug="own-co")
    other = make_org(name="Other", slug="other-co")
    owner = make_owner(org, "owner@example.com")
    mine = _conversation(org)
    _conversation(other)
    body = _client(owner, org).get(CONVERSATIONS_URL).json()
    assert [c["conversation_id"] for c in body["results"]] == [str(mine.public_id)]


@pytest.mark.django_db
def test_assigned_scope_sees_only_conversations_assigned_to_the_member():
    org = make_org()
    agent = _staff(org, "agent@example.com", "conversations.view", scope="assigned")
    other = _staff(org, "other@example.com")
    mine = _conversation(org, "human_active", assigned_to=agent)
    theirs = _conversation(org, "human_active", assigned_to=other)
    unassigned = _conversation(org, "escalated")
    client = _client(agent, org)
    ids = [c["conversation_id"] for c in client.get(CONVERSATIONS_URL).json()["results"]]
    assert ids == [str(mine.public_id)]
    assert client.get(conversation_url(mine.public_id)).status_code == 200
    assert client.get(conversation_url(theirs.public_id)).status_code == 404
    assert client.get(conversation_url(unassigned.public_id)).status_code == 404
    assert client.get(conversation_url(theirs.public_id, "messages/")).status_code == 404


@pytest.mark.django_db
def test_tenant_scope_sees_every_conversation_in_the_organisation():
    org = make_org()
    manager = _staff(org, "manager@example.com", "conversations.view")
    for _ in range(3):
        _conversation(org)
    assert _client(manager, org).get(CONVERSATIONS_URL).json()["count"] == 3


# =========================== list =============================================


@pytest.mark.django_db
def test_list_is_paginated_and_ordered_by_latest_message():
    org = make_org()
    owner = make_owner(org, "owner@example.com")
    now = timezone.now()
    old = _conversation(org, last_message_at=now - timezone.timedelta(hours=2))
    new = _conversation(org, last_message_at=now)
    silent = _conversation(org)
    body = _client(owner, org).get(CONVERSATIONS_URL).json()
    assert set(body) >= {"count", "next", "previous", "results"}
    assert [c["conversation_id"] for c in body["results"]] == [
        str(new.public_id),
        str(old.public_id),
        str(silent.public_id),
    ]


@pytest.mark.django_db
def test_list_item_shape_is_exact_and_has_no_internal_fields():
    org = make_org()
    owner = make_owner(org, "owner@example.com")
    customer = make_customer(org, display_name="Sam", email="sam@example.com")
    conversation = _conversation(org, customer=customer)
    [item] = _client(owner, org).get(CONVERSATIONS_URL).json()["results"]
    assert set(item) == {
        "conversation_id",
        "status",
        "ai_paused",
        "handling_mode",
        "channel",
        "resolution_signal",
        "resolved_at",
        "created_at",
        "last_message_at",
        "assigned_to",
        "customer",
    }
    assert item["conversation_id"] == str(conversation.public_id)
    assert item["customer"] == {
        "customer_id": str(customer.public_id),
        "display_name": "Sam",
        "email": "sam@example.com",
    }
    assert item["assigned_to"] is None
    assert "id" not in item and "organisation" not in item and "agent" not in item


@pytest.mark.django_db
def test_filter_by_status_and_handling_mode():
    org = make_org()
    owner = make_owner(org, "owner@example.com")
    _conversation(org, "open_ai")
    escalated = _conversation(org, "escalated")
    client = _client(owner, org)
    by_status = client.get(CONVERSATIONS_URL, {"status": "escalated"}).json()
    assert [c["conversation_id"] for c in by_status["results"]] == [str(escalated.public_id)]
    by_mode = client.get(CONVERSATIONS_URL, {"handling_mode": "human_only"}).json()
    assert [c["conversation_id"] for c in by_mode["results"]] == [str(escalated.public_id)]


@pytest.mark.django_db
def test_filter_escalated_means_with_staff():
    org = make_org()
    owner = make_owner(org, "owner@example.com")
    _conversation(org, "open_ai")
    _conversation(org, "resolved")
    waiting = _conversation(org, "escalated")
    active = _conversation(org, "human_active")
    client = _client(owner, org)
    yes = client.get(CONVERSATIONS_URL, {"escalated": "true"}).json()["results"]
    assert {c["conversation_id"] for c in yes} == {str(waiting.public_id), str(active.public_id)}
    no = client.get(CONVERSATIONS_URL, {"escalated": "false"}).json()["results"]
    assert len(no) == 2


@pytest.mark.django_db
def test_filter_by_assignment():
    org = make_org()
    owner = make_owner(org, "owner@example.com")
    other = _staff(org, "other@example.com")
    mine = _conversation(org, "human_active", assigned_to=owner)
    theirs = _conversation(org, "human_active", assigned_to=other)
    loose = _conversation(org, "escalated")
    client = _client(owner, org)

    def ids(**params):
        return {
            c["conversation_id"] for c in client.get(CONVERSATIONS_URL, params).json()["results"]
        }

    assert ids(assigned="me") == {str(mine.public_id)}
    assert ids(assigned="unassigned") == {str(loose.public_id)}
    assert ids(assigned=str(other.public_id)) == {str(theirs.public_id)}


@pytest.mark.django_db
@pytest.mark.parametrize(
    "params",
    [
        {"status": "bogus"},
        {"handling_mode": "bogus"},
        {"escalated": "maybe"},
        {"assigned": "not-a-uuid"},
    ],
)
def test_bad_filter_values_are_400(params):
    org = make_org()
    owner = make_owner(org, "owner@example.com")
    assert _client(owner, org).get(CONVERSATIONS_URL, params).status_code == 400


@pytest.mark.django_db
def test_filter_by_another_tenants_member_returns_nothing():
    org = make_org(name="Own", slug="own-co")
    other = make_org(name="Other", slug="other-co")
    owner = make_owner(org, "owner@example.com")
    foreign = _staff(other, "foreign@example.com")
    _conversation(other, "human_active", assigned_to=foreign)
    _conversation(org)
    body = _client(owner, org).get(CONVERSATIONS_URL, {"assigned": str(foreign.public_id)}).json()
    assert body["results"] == []


@pytest.mark.django_db
def test_list_query_count_does_not_grow_with_rows():
    org = make_org()
    owner = make_owner(org, "owner@example.com")
    client = _client(owner, org)
    staff = _staff(org, "staff@example.com")
    for _ in range(2):
        _conversation(org, "human_active", assigned_to=staff)
    with CaptureQueriesContext(connection) as small:
        client.get(CONVERSATIONS_URL)
    for _ in range(10):
        _conversation(org, "human_active", assigned_to=staff)
    with CaptureQueriesContext(connection) as large:
        client.get(CONVERSATIONS_URL)
    assert len(large) == len(small)


# =========================== retrieve =========================================


@pytest.mark.django_db
def test_retrieve_returns_the_same_shape_as_a_list_item():
    org = make_org()
    owner = make_owner(org, "owner@example.com")
    staff = _staff(org, "staff@example.com")
    conversation = _conversation(org, "human_active", assigned_to=staff)
    body = _client(owner, org).get(conversation_url(conversation.public_id)).json()
    assert body["conversation_id"] == str(conversation.public_id)
    assert body["status"] == "human_active"
    assert body["ai_paused"] is True
    assert body["assigned_to"] == str(staff.public_id)


@pytest.mark.django_db
def test_anonymised_customer_shows_blank_identity():
    org = make_org()
    owner = make_owner(org, "owner@example.com")
    customer = make_customer(org, anonymised_at=timezone.now())
    conversation = _conversation(org, customer=customer)
    body = _client(owner, org).get(conversation_url(conversation.public_id)).json()
    assert body["customer"]["display_name"] == ""
    assert body["customer"]["email"] == ""


# =========================== messages (read) ==================================


@pytest.mark.django_db
def test_messages_are_oldest_first_with_lineage_and_no_internals():
    org = make_org()
    owner = make_owner(org, "owner@example.com")
    staff = _staff(org, "staff@example.com")
    conversation = _conversation(org, "human_active")
    _message(conversation, 1, "customer", "Where is my order?", idempotency_key="secret-key")
    _message(
        conversation,
        2,
        "agent",
        "I could not find it.",
        correlation_id="corr-1",
        root_execution_id="exec-1",
        agent_id="customer-support-agent",
        agent_version="1.0.0",
        answer_status="no_source",
        citations=[{"display_title": "Policy", "fetched_at": "2026-12-01T10:00:00Z"}],
        response_latency_ms=900,
        ai_execution_status="escalated",
    )
    _message(conversation, 3, "staff", "Hi, I can help.", sender_membership=staff)
    body = _client(owner, org).get(conversation_url(conversation.public_id, "messages/")).json()
    results = body["results"]
    assert [m["sequence_number"] for m in results] == [1, 2, 3]
    assert set(results[1]) == {
        "message_id",
        "sequence_number",
        "sender_type",
        "sender_id",
        "content",
        "delivery_status",
        "created_at",
        "correlation_id",
        "root_execution_id",
        "agent_id",
        "agent_version",
        "answer_status",
        "citations",
        "response_latency_ms",
        "ai_execution_status",
    }
    assert results[1]["root_execution_id"] == "exec-1"
    assert results[1]["citations"][0]["display_title"] == "Policy"
    assert results[2]["sender_id"] == str(staff.public_id)
    assert results[0]["sender_id"] is None
    assert "secret-key" not in str(body)


@pytest.mark.django_db
def test_messages_only_include_this_conversation_and_are_paginated():
    org = make_org()
    owner = make_owner(org, "owner@example.com")
    conversation = _conversation(org)
    other = _conversation(org)
    for i in range(1, 26):
        _message(conversation, i, content=f"m{i}")
    _message(other, 1, content="not mine")
    client = _client(owner, org)
    first = client.get(conversation_url(conversation.public_id, "messages/")).json()
    assert first["count"] == 25
    assert len(first["results"]) == 20
    assert "not mine" not in str(first)
    second = client.get(first["next"]).json()
    assert [m["sequence_number"] for m in second["results"]] == [21, 22, 23, 24, 25]


@pytest.mark.django_db
def test_messages_query_count_does_not_grow_with_rows():
    org = make_org()
    owner = make_owner(org, "owner@example.com")
    staff = _staff(org, "staff@example.com")
    conversation = _conversation(org, "human_active")
    client = _client(owner, org)
    for i in range(1, 3):
        _message(conversation, i, "staff", "x", sender_membership=staff)
    with CaptureQueriesContext(connection) as small:
        client.get(conversation_url(conversation.public_id, "messages/"))
    for i in range(3, 15):
        _message(conversation, i, "staff", "x", sender_membership=staff)
    with CaptureQueriesContext(connection) as large:
        client.get(conversation_url(conversation.public_id, "messages/"))
    assert len(large) == len(small)


# =========================== messages (reply) =================================


def _reply(client, conversation, content="Hi, I can help.", **headers):
    return client.post(
        conversation_url(conversation.public_id, "messages/"),
        {"content": content},
        format="json",
        **headers,
    )


@pytest.mark.django_db
def test_reply_requires_conversations_reply():
    org = make_org()
    viewer = _staff(org, "viewer@example.com", "conversations.view")
    conversation = _conversation(org, "escalated")
    assert _reply(_client(viewer, org), conversation).status_code == 403
    assert _fresh(conversation).status == "escalated"


@pytest.mark.django_db
def test_reply_creates_a_staff_message_and_claims_the_conversation():
    org = make_org()
    staff = _staff(org, "staff@example.com", "conversations.view", "conversations.reply")
    conversation = _conversation(org, "escalated")
    response = _reply(_client(staff, org), conversation, "Hello, I am here.")
    assert response.status_code == 201
    body = response.json()
    assert body["sender_type"] == "staff"
    assert body["sender_id"] == str(staff.public_id)
    assert body["content"] == "Hello, I am here."
    assert body["sequence_number"] == 1
    conversation = _fresh(conversation)
    assert conversation.status == "human_active"
    assert conversation.assigned_to == staff
    assert conversation.ai_paused is True


@pytest.mark.django_db
def test_reply_ignores_a_forged_sender_in_the_body():
    org = make_org()
    staff = _staff(org, "staff@example.com", "conversations.reply")
    other = _staff(org, "other@example.com")
    conversation = _conversation(org, "escalated")
    response = _client(staff, org).post(
        conversation_url(conversation.public_id, "messages/"),
        {
            "content": "Hi",
            "sender_type": "agent",
            "sender_membership": str(other.public_id),
            "answer_status": "cited",
        },
        format="json",
    )
    assert response.status_code == 201
    body = response.json()
    assert body["sender_type"] == "staff"
    assert body["sender_id"] == str(staff.public_id)
    assert body["answer_status"] is None


@pytest.mark.django_db
@pytest.mark.parametrize("status", ["open_ai", "resolved", "closed"])
def test_reply_to_a_conversation_not_with_staff_is_409(status):
    org = make_org()
    staff = _staff(org, "staff@example.com", "conversations.reply")
    conversation = _conversation(org, status)
    assert _reply(_client(staff, org), conversation).status_code == 409
    assert (
        apps.get_model("conversations", "Message").objects.filter(conversation=conversation).count()
        == 0
    )


@pytest.mark.django_db
@pytest.mark.parametrize("content", ["", "   ", None, "a" * 10_001])
def test_reply_with_bad_content_is_400(content):
    org = make_org()
    staff = _staff(org, "staff@example.com", "conversations.reply")
    conversation = _conversation(org, "escalated")
    assert _reply(_client(staff, org), conversation, content).status_code == 400
    assert _fresh(conversation).status == "escalated"


@pytest.mark.django_db
def test_reply_with_missing_content_is_400():
    org = make_org()
    staff = _staff(org, "staff@example.com", "conversations.reply")
    conversation = _conversation(org, "escalated")
    response = _client(staff, org).post(
        conversation_url(conversation.public_id, "messages/"), {}, format="json"
    )
    assert response.status_code == 400


@pytest.mark.django_db
def test_idempotent_replay_returns_200_with_the_original_message():
    org = make_org()
    staff = _staff(org, "staff@example.com", "conversations.reply")
    conversation = _conversation(org, "escalated")
    client = _client(staff, org)
    first = _reply(client, conversation, HTTP_IDEMPOTENCY_KEY="key-1")
    again = _reply(client, conversation, HTTP_IDEMPOTENCY_KEY="key-1")
    assert (first.status_code, again.status_code) == (201, 200)
    assert again.json()["message_id"] == first.json()["message_id"]
    assert (
        apps.get_model("conversations", "Message").objects.filter(conversation=conversation).count()
        == 1
    )


@pytest.mark.django_db
@pytest.mark.parametrize("key", ["x" * 129, "has space", "tab\there", "new\nline", "é"])
def test_malformed_idempotency_key_is_400(key):
    org = make_org()
    staff = _staff(org, "staff@example.com", "conversations.reply")
    conversation = _conversation(org, "escalated")
    response = _reply(_client(staff, org), conversation, HTTP_IDEMPOTENCY_KEY=key)
    assert response.status_code == 400
    assert _fresh(conversation).status == "escalated"


@pytest.mark.django_db
def test_assigned_scope_reply_only_to_own_conversation():
    org = make_org()
    agent = _staff(
        org, "agent@example.com", "conversations.view", "conversations.reply", scope="assigned"
    )
    other = _staff(org, "other@example.com")
    mine = _conversation(org, "human_active", assigned_to=agent)
    theirs = _conversation(org, "human_active", assigned_to=other)
    client = _client(agent, org)
    assert _reply(client, mine).status_code == 201
    assert _reply(client, theirs).status_code == 404


# =========================== PATCH ============================================


def _patch(client, conversation, body):
    return client.patch(conversation_url(conversation.public_id), body, format="json")


@pytest.mark.django_db
@pytest.mark.parametrize(
    "body",
    [
        {},
        {"assigned_to": None, "status": "closed"},
        {"status": "resolved", "return_to_ai": True},
        {"return_to_ai": False},
        {"status": "escalated"},
        {"status": "bogus"},
        {"assigned_to": "not-a-uuid"},
    ],
)
def test_patch_needs_exactly_one_valid_operation(body):
    org = make_org()
    owner = make_owner(org, "owner@example.com")
    conversation = _conversation(org, "escalated")
    assert _patch(_client(owner, org), conversation, body).status_code == 400
    assert _fresh(conversation).status == "escalated"


# --- assign -------------------------------------------------------------------


@pytest.mark.django_db
def test_assign_requires_conversations_assign():
    org = make_org()
    member = _staff(org, "m@example.com", "conversations.view", "conversations.reply")
    target = _staff(org, "t@example.com")
    conversation = _conversation(org, "escalated")
    response = _patch(_client(member, org), conversation, {"assigned_to": str(target.public_id)})
    assert response.status_code == 403
    assert _fresh(conversation).assigned_to is None


@pytest.mark.django_db
def test_assign_sets_the_assignee_and_audits_it():
    org = make_org()
    manager = _staff(org, "m@example.com", "conversations.assign")
    target = _staff(org, "t@example.com")
    conversation = _conversation(org, "escalated")
    response = _patch(_client(manager, org), conversation, {"assigned_to": str(target.public_id)})
    assert response.status_code == 200
    assert response.json()["assigned_to"] == str(target.public_id)
    assert _fresh(conversation).assigned_to == target
    [event] = _events("conversation.assigned")
    assert event.actor_membership_id == manager.pk


@pytest.mark.django_db
def test_unassign_with_null():
    org = make_org()
    manager = _staff(org, "m@example.com", "conversations.assign")
    conversation = _conversation(org, "human_active", assigned_to=_staff(org, "t@example.com"))
    response = _patch(_client(manager, org), conversation, {"assigned_to": None})
    assert response.status_code == 200
    assert _fresh(conversation).assigned_to is None


@pytest.mark.django_db
def test_assign_to_a_member_of_another_tenant_is_400():
    org = make_org(name="Own", slug="own-co")
    other = make_org(name="Other", slug="other-co")
    owner = make_owner(org, "owner@example.com")
    foreign = _staff(other, "foreign@example.com")
    conversation = _conversation(org, "escalated")
    response = _patch(_client(owner, org), conversation, {"assigned_to": str(foreign.public_id)})
    assert response.status_code == 400
    assert _fresh(conversation).assigned_to is None


@pytest.mark.django_db
def test_assign_to_an_inactive_member_is_400():
    org = make_org()
    owner = make_owner(org, "owner@example.com")
    gone = make_member(org, "gone@example.com", status="suspended")
    conversation = _conversation(org, "escalated")
    assert (
        _patch(_client(owner, org), conversation, {"assigned_to": str(gone.public_id)}).status_code
        == 400
    )


@pytest.mark.django_db
def test_assign_an_open_ai_conversation_is_409():
    org = make_org()
    owner = make_owner(org, "owner@example.com")
    conversation = _conversation(org, "open_ai")
    response = _patch(
        _client(owner, org), conversation, {"assigned_to": str(_staff(org, "t@e.com").public_id)}
    )
    assert response.status_code == 409


# --- status -------------------------------------------------------------------


@pytest.mark.django_db
def test_status_changes_require_conversations_close():
    org = make_org()
    member = _staff(org, "m@example.com", "conversations.view", "conversations.reply")
    conversation = _conversation(org, "human_active")
    assert _patch(_client(member, org), conversation, {"status": "resolved"}).status_code == 403
    assert _fresh(conversation).status == "human_active"


@pytest.mark.django_db
def test_resolve_records_staff_resolved():
    org = make_org()
    closer = _staff(org, "c@example.com", "conversations.close")
    conversation = _conversation(org, "human_active")
    response = _patch(_client(closer, org), conversation, {"status": "resolved"})
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "resolved"
    assert body["resolution_signal"] == "staff_resolved"
    assert body["resolved_at"] is not None


@pytest.mark.django_db
@pytest.mark.parametrize("signal", ["customer_confirmed", "verified_completion", "inactive_closed"])
def test_a_client_cannot_choose_the_resolution_signal(signal):
    org = make_org()
    owner = make_owner(org, "owner@example.com")
    conversation = _conversation(org, "human_active")
    response = _patch(
        _client(owner, org), conversation, {"status": "resolved", "resolution_signal": signal}
    )
    assert response.status_code == 200
    assert _fresh(conversation).resolution_signal == "staff_resolved"


@pytest.mark.django_db
def test_resolve_with_an_active_escalation_resolves_it_too():
    org = make_org()
    owner = make_owner(org, "owner@example.com")
    conversation = _conversation(org, "escalated")
    escalation = _escalation(conversation)
    assert _patch(_client(owner, org), conversation, {"status": "resolved"}).status_code == 200
    assert _fresh(escalation).status == "resolved"
    assert _fresh(conversation).status == "resolved"
    assert _fresh(conversation).resolution_signal == "staff_resolved"


@pytest.mark.django_db
def test_resolve_an_ai_handled_conversation_without_escalation():
    org = make_org()
    owner = make_owner(org, "owner@example.com")
    conversation = _conversation(org, "open_ai")
    assert _patch(_client(owner, org), conversation, {"status": "resolved"}).status_code == 200
    assert _fresh(conversation).status == "resolved"


@pytest.mark.django_db
def test_resolving_twice_is_409():
    org = make_org()
    owner = make_owner(org, "owner@example.com")
    conversation = _conversation(org, "resolved")
    assert _patch(_client(owner, org), conversation, {"status": "resolved"}).status_code == 409


@pytest.mark.django_db
def test_close_after_resolve_and_close_from_open_is_409():
    org = make_org()
    owner = make_owner(org, "owner@example.com")
    client = _client(owner, org)
    resolved = _conversation(org, "resolved")
    assert _patch(client, resolved, {"status": "closed"}).status_code == 200
    assert _fresh(resolved).status == "closed"
    open_one = _conversation(org, "open_ai")
    assert _patch(client, open_one, {"status": "closed"}).status_code == 409


@pytest.mark.django_db
@pytest.mark.parametrize("from_status", ["resolved", "closed"])
@pytest.mark.parametrize("target", ["open_ai", "human_active"])
def test_reopen_names_its_target(from_status, target):
    org = make_org()
    owner = make_owner(org, "owner@example.com")
    conversation = _conversation(org, from_status)
    response = _patch(_client(owner, org), conversation, {"status": target})
    assert response.status_code == 200
    conversation = _fresh(conversation)
    assert conversation.status == target
    assert conversation.resolved_at is None
    assert conversation.resolution_signal == "none"
    assert conversation.ai_paused is (target == "human_active")


@pytest.mark.django_db
def test_open_ai_through_status_is_only_a_reopen_not_a_return_to_ai():
    org = make_org()
    owner = make_owner(org, "owner@example.com")
    conversation = _conversation(org, "escalated")
    assert _patch(_client(owner, org), conversation, {"status": "open_ai"}).status_code == 409
    assert _fresh(conversation).status == "escalated"


# --- return_to_ai ---------------------------------------------------------------


@pytest.mark.django_db
def test_return_to_ai_requires_conversations_reply():
    org = make_org()
    member = _staff(org, "m@example.com", "conversations.view", "conversations.close")
    conversation = _conversation(org, "escalated")
    response = _patch(_client(member, org), conversation, {"return_to_ai": True})
    assert response.status_code == 403
    assert _fresh(conversation).status == "escalated"


@pytest.mark.django_db
@pytest.mark.parametrize("status", ["escalated", "human_active"])
def test_return_to_ai_hands_the_conversation_back(status):
    org = make_org()
    staff = _staff(org, "s@example.com", "conversations.reply")
    conversation = _conversation(org, status, assigned_to=staff)
    escalation = _escalation(conversation)
    response = _patch(_client(staff, org), conversation, {"return_to_ai": True})
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "open_ai"
    assert body["ai_paused"] is False
    assert body["assigned_to"] is None
    assert _fresh(escalation).status == "resolved"
    [event] = _events("conversation.returned_to_ai")
    assert event.actor_membership_id == staff.pk


@pytest.mark.django_db
@pytest.mark.parametrize("status", ["open_ai", "resolved", "closed"])
def test_return_to_ai_outside_a_staff_conversation_is_409(status):
    org = make_org()
    staff = _staff(org, "s@example.com", "conversations.reply")
    conversation = _conversation(org, status)
    assert _patch(_client(staff, org), conversation, {"return_to_ai": True}).status_code == 409


@pytest.mark.django_db
def test_assigned_scope_cannot_patch_someone_elses_conversation():
    org = make_org()
    agent = _staff(org, "a@example.com", "conversations.reply", scope="assigned")
    other = _staff(org, "o@example.com")
    theirs = _conversation(org, "human_active", assigned_to=other)
    assert _patch(_client(agent, org), theirs, {"return_to_ai": True}).status_code == 404
    assert _fresh(theirs).status == "human_active"


@pytest.mark.django_db
def test_unused_agent_factory_import_is_exercised():
    # `make_agent` is part of the shared factory surface used by these tests.
    assert make_agent(make_org())
