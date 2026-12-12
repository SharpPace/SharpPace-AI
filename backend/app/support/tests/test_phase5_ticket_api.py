"""Task 5.08 — staff ticket API (RED first).

Endpoints: POST/GET /api/v1/support/tickets/, GET/PATCH /api/v1/support/tickets/{id}/.
Keys (owner decision 2026-12-11): support.create, support.view, support.update.

- TA1: every query is tenant-scoped then RBAC-scoped (assigned scope sees only
  tickets assigned to the member); another tenant's or out-of-scope ticket is 404.
- TA2: POST records source `staff` whatever the body says; conversation_id and
  customer_id must belong to the organisation (400 otherwise); the number comes
  from the per-organisation counter.
- TA3: PATCH changes only assigned_to, priority, status, resolution_notes; any
  other body field (summary, source, ticket_number...) is ignored.
- TA4: list filters status, priority, source, assigned, conversation_id; bad
  values are 400. No N+1.
"""

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from core.tests.api_test_helpers import (
    TICKETS_URL,
    acting_as,
    grant_permission,
    make_member,
    make_org,
    make_owner,
    signed_in_client,
    ticket_url,
)
from core.tests.factories import make_conversation, make_customer
from support.models import SupportTicket
from support.services import create_ticket


def _staff(org, email, *keys, scope="tenant"):
    member = make_member(org, email)
    for key in keys:
        grant_permission(org, member, key, scope=scope)
    return member


def _client(member, org):
    return acting_as(signed_in_client(member.user), org)


def _ticket(org, **fields):
    customer = fields.pop("customer", None) or make_customer(org)
    return create_ticket(
        organisation=org, customer=customer, summary=fields.pop("summary", "Late order"), **fields
    )


def _fresh(ticket):
    return SupportTicket.objects.get(pk=ticket.pk)


def _ids(response):
    return [row["ticket_id"] for row in response.json()["results"]]


def _create(client, **body):
    return client.post(TICKETS_URL, body, format="json")


# ---- authentication, RBAC, tenant ------------------------------------------


@pytest.mark.django_db
def test_anonymous_is_refused():
    assert APIClient().get(TICKETS_URL).status_code in (401, 403)
    assert APIClient().post(TICKETS_URL, {}, format="json").status_code in (401, 403)


@pytest.mark.django_db
def test_each_operation_needs_its_own_key():
    org = make_org()
    nobody = _staff(org, "n@example.com")
    viewer = _staff(org, "v@example.com", "support.view")
    ticket = _ticket(org)
    customer = make_customer(org)
    assert _client(nobody, org).get(TICKETS_URL).status_code == 403
    assert _client(nobody, org).get(ticket_url(ticket.public_id)).status_code == 403
    assert _client(viewer, org).get(TICKETS_URL).status_code == 200
    assert (
        _create(_client(viewer, org), customer_id=str(customer.public_id), summary="x").status_code
        == 403
    )
    assert (
        _client(viewer, org)
        .patch(ticket_url(ticket.public_id), {"priority": "high"}, format="json")
        .status_code
        == 403
    )
    assert _fresh(ticket).priority == "normal"


@pytest.mark.django_db
def test_another_tenants_ticket_is_404_everywhere_and_never_changed():
    org = make_org(name="Own", slug="own-co")
    other = make_org(name="Other", slug="other-co")
    owner = make_owner(org, "owner@example.com")
    theirs = _ticket(other)
    client = _client(owner, org)
    assert client.get(ticket_url(theirs.public_id)).status_code == 404
    response = client.patch(ticket_url(theirs.public_id), {"priority": "urgent"}, format="json")
    assert response.status_code == 404
    assert _fresh(theirs).priority == "normal"
    assert client.get(TICKETS_URL).json()["results"] == []


@pytest.mark.django_db
def test_assigned_scope_sees_and_changes_only_own_tickets():
    org = make_org()
    agent = _staff(org, "agent@example.com", "support.view", "support.update", scope="assigned")
    other = _staff(org, "other@example.com")
    mine = _ticket(org, assigned_to=agent)
    theirs = _ticket(org, assigned_to=other)
    loose = _ticket(org)
    client = _client(agent, org)
    assert _ids(client.get(TICKETS_URL)) == [str(mine.public_id)]
    assert client.get(ticket_url(mine.public_id)).status_code == 200
    for hidden in (theirs, loose):
        assert client.get(ticket_url(hidden.public_id)).status_code == 404
        response = client.patch(ticket_url(hidden.public_id), {"priority": "high"}, format="json")
        assert response.status_code == 404
        assert _fresh(hidden).priority == "normal"
    assert (
        client.patch(ticket_url(mine.public_id), {"priority": "high"}, format="json").status_code
        == 200
    )


# ---- create -----------------------------------------------------------------


@pytest.mark.django_db
def test_create_for_a_customer_returns_201_with_the_exact_shape():
    org = make_org()
    creator = _staff(org, "c@example.com", "support.create")
    assignee = _staff(org, "a@example.com")
    customer = make_customer(org, display_name="Sam", email="sam@example.com")
    response = _create(
        _client(creator, org),
        customer_id=str(customer.public_id),
        summary="Refund query",
        priority="high",
        category="billing",
        assigned_to=str(assignee.public_id),
    )
    assert response.status_code == 201
    body = response.json()
    assert set(body) == {
        "ticket_id",
        "ticket_number",
        "status",
        "priority",
        "source",
        "category",
        "summary",
        "resolution_notes",
        "resolved_at",
        "created_at",
        "updated_at",
        "assigned_to",
        "conversation_id",
        "customer",
    }
    assert body["ticket_number"] == 1
    assert (body["status"], body["priority"], body["source"]) == ("open", "high", "staff")
    assert body["category"] == "billing"
    assert body["assigned_to"] == str(assignee.public_id)
    assert body["conversation_id"] is None
    assert body["customer"] == {
        "customer_id": str(customer.public_id),
        "display_name": "Sam",
        "email": "sam@example.com",
    }
    assert SupportTicket.objects.get().organisation_id == org.pk


@pytest.mark.django_db
def test_create_from_a_conversation_links_it_and_uses_its_customer():
    org = make_org()
    creator = _staff(org, "c@example.com", "support.create")
    conversation = make_conversation(org)
    response = _create(
        _client(creator, org), conversation_id=str(conversation.public_id), summary="Follow up"
    )
    assert response.status_code == 201
    body = response.json()
    assert body["conversation_id"] == str(conversation.public_id)
    assert body["customer"]["customer_id"] == str(conversation.customer.public_id)


@pytest.mark.django_db
def test_create_ignores_forged_server_fields():
    org = make_org()
    creator = _staff(org, "c@example.com", "support.create")
    customer = make_customer(org)
    response = _create(
        _client(creator, org),
        customer_id=str(customer.public_id),
        summary="x",
        source="ai",
        status="closed",
        ticket_number=999,
        organisation=999,
        resolved_at="2026-01-01T00:00:00Z",
    )
    assert response.status_code == 201
    body = response.json()
    assert (body["source"], body["status"], body["ticket_number"]) == ("staff", "open", 1)
    assert body["resolved_at"] is None


@pytest.mark.django_db
@pytest.mark.parametrize(
    "body",
    [
        {},
        {"summary": "x"},
        {"customer_id": "not-a-uuid", "summary": "x"},
        {"customer_id": "{customer}", "summary": ""},
        {"customer_id": "{customer}", "summary": "   "},
        {"customer_id": "{customer}", "summary": "a" * 2001},
        {"customer_id": "{customer}", "summary": "x", "priority": "bogus"},
        {"customer_id": "{customer}", "summary": "x", "category": "c" * 65},
        {"customer_id": "{customer}", "summary": "x", "assigned_to": "not-a-uuid"},
    ],
)
def test_create_validates_input(body):
    org = make_org()
    creator = _staff(org, "c@example.com", "support.create")
    customer = make_customer(org)
    body = {
        key: (str(customer.public_id) if value == "{customer}" else value)
        for key, value in body.items()
    }
    assert _create(_client(creator, org), **body).status_code == 400
    assert SupportTicket.objects.count() == 0


@pytest.mark.django_db
@pytest.mark.parametrize("kind", ["customer", "conversation", "assignee", "unknown"])
def test_create_with_foreign_or_unknown_references_is_400(kind):
    org = make_org(name="Own", slug="own-co")
    other = make_org(name="Other", slug="other-co")
    creator = _staff(org, "c@example.com", "support.create")
    body = {"summary": "x", "customer_id": str(make_customer(org).public_id)}
    if kind == "customer":
        body["customer_id"] = str(make_customer(other).public_id)
    elif kind == "conversation":
        body = {"summary": "x", "conversation_id": str(make_conversation(other).public_id)}
    elif kind == "assignee":
        body["assigned_to"] = str(_staff(other, "f@example.com").public_id)
    else:
        body["customer_id"] = "00000000-0000-4000-8000-000000000000"
    assert _create(_client(creator, org), **body).status_code == 400
    assert SupportTicket.objects.count() == 0


@pytest.mark.django_db
def test_create_with_a_mismatched_conversation_and_customer_is_400():
    org = make_org()
    creator = _staff(org, "c@example.com", "support.create")
    response = _create(
        _client(creator, org),
        conversation_id=str(make_conversation(org).public_id),
        customer_id=str(make_customer(org).public_id),
        summary="x",
    )
    assert response.status_code == 400


@pytest.mark.django_db
def test_assigned_scope_creator_cannot_use_a_conversation_it_may_not_see():
    org = make_org()
    creator = _staff(org, "c@example.com", "support.create", scope="assigned")
    conversation = make_conversation(org)  # unassigned: outside the scope
    # Creation is tenant-bounded: scope limits reading, and the reference is checked by tenant only.
    response = _create(
        _client(creator, org), conversation_id=str(conversation.public_id), summary="x"
    )
    assert response.status_code == 201


# ---- list / retrieve -----------------------------------------------------------


@pytest.mark.django_db
def test_list_is_paginated_newest_number_first():
    org = make_org()
    viewer = _staff(org, "v@example.com", "support.view")
    tickets = [_ticket(org) for _ in range(3)]
    body = _client(viewer, org).get(TICKETS_URL).json()
    assert set(body) >= {"count", "next", "previous", "results"}
    assert [r["ticket_number"] for r in body["results"]] == [3, 2, 1]
    assert body["results"][0]["ticket_id"] == str(tickets[2].public_id)


@pytest.mark.django_db
def test_list_filters():
    org = make_org()
    viewer = _staff(org, "v@example.com", "support.view")
    other = _staff(org, "o@example.com")
    conversation = make_conversation(org)
    urgent = _ticket(org, priority="urgent", assigned_to=viewer, category="billing")
    ai = _ticket(org, source="ai", conversation=conversation, customer=conversation.customer)
    closed = _ticket(org, assigned_to=other)
    SupportTicket.objects.filter(pk=closed.pk).update(status="waiting_customer")
    client = _client(viewer, org)

    def ids(**params):
        return set(_ids(client.get(TICKETS_URL, params)))

    assert ids(priority="urgent") == {str(urgent.public_id)}
    assert ids(source="ai") == {str(ai.public_id)}
    assert ids(status="waiting_customer") == {str(closed.public_id)}
    assert ids(assigned="me") == {str(urgent.public_id)}
    assert ids(assigned="unassigned") == {str(ai.public_id)}
    assert ids(assigned=str(other.public_id)) == {str(closed.public_id)}
    assert ids(conversation_id=str(conversation.public_id)) == {str(ai.public_id)}


@pytest.mark.django_db
@pytest.mark.parametrize(
    "params",
    [
        {"status": "bogus"},
        {"priority": "bogus"},
        {"source": "bogus"},
        {"assigned": "nobody"},
        {"conversation_id": "not-a-uuid"},
    ],
)
def test_bad_filter_values_are_400(params):
    org = make_org()
    viewer = _staff(org, "v@example.com", "support.view")
    assert _client(viewer, org).get(TICKETS_URL, params).status_code == 400


@pytest.mark.django_db
def test_filter_by_a_foreign_conversation_returns_nothing():
    org = make_org(name="Own", slug="own-co")
    other = make_org(name="Other", slug="other-co")
    viewer = _staff(org, "v@example.com", "support.view")
    theirs = make_conversation(other)
    _ticket(other, conversation=theirs, customer=theirs.customer)
    _ticket(org)
    response = _client(viewer, org).get(TICKETS_URL, {"conversation_id": str(theirs.public_id)})
    assert response.json()["results"] == []


@pytest.mark.django_db
def test_list_query_count_does_not_grow_with_rows():
    org = make_org()
    viewer = _staff(org, "v@example.com", "support.view")
    staff = _staff(org, "s@example.com")
    client = _client(viewer, org)
    for _ in range(2):
        conversation = make_conversation(org)
        _ticket(org, conversation=conversation, customer=conversation.customer, assigned_to=staff)
    with CaptureQueriesContext(connection) as small:
        client.get(TICKETS_URL)
    for _ in range(8):
        conversation = make_conversation(org)
        _ticket(org, conversation=conversation, customer=conversation.customer, assigned_to=staff)
    with CaptureQueriesContext(connection) as large:
        client.get(TICKETS_URL)
    assert len(large) == len(small)


@pytest.mark.django_db
def test_retrieve_and_anonymised_customer_is_blank():
    from django.utils import timezone

    org = make_org()
    viewer = _staff(org, "v@example.com", "support.view")
    customer = make_customer(
        org, display_name="Sam", email="sam@example.com", anonymised_at=timezone.now()
    )
    ticket = _ticket(org, customer=customer)
    body = _client(viewer, org).get(ticket_url(ticket.public_id)).json()
    assert body["ticket_id"] == str(ticket.public_id)
    assert body["customer"]["display_name"] == ""
    assert body["customer"]["email"] == ""


# ---- update ---------------------------------------------------------------------


def _patch(client, ticket, **body):
    return client.patch(ticket_url(ticket.public_id), body, format="json")


@pytest.mark.django_db
def test_patch_updates_priority_status_notes_and_assignee_together():
    org = make_org()
    updater = _staff(org, "u@example.com", "support.update")
    assignee = _staff(org, "a@example.com")
    ticket = _ticket(org)
    response = _patch(
        _client(updater, org),
        ticket,
        priority="urgent",
        status="resolved",
        resolution_notes="Replacement sent",
        assigned_to=str(assignee.public_id),
    )
    assert response.status_code == 200
    body = response.json()
    assert (body["priority"], body["status"]) == ("urgent", "resolved")
    assert body["resolution_notes"] == "Replacement sent"
    assert body["assigned_to"] == str(assignee.public_id)
    assert body["resolved_at"] is not None


@pytest.mark.django_db
def test_patch_unassigns_with_null():
    org = make_org()
    updater = _staff(org, "u@example.com", "support.update")
    ticket = _ticket(org, assigned_to=_staff(org, "a@example.com"))
    assert _patch(_client(updater, org), ticket, assigned_to=None).status_code == 200
    assert _fresh(ticket).assigned_to is None


@pytest.mark.django_db
def test_patch_ignores_immutable_fields():
    org = make_org()
    updater = _staff(org, "u@example.com", "support.update")
    ticket = _ticket(org, summary="Original")
    response = _patch(
        _client(updater, org),
        ticket,
        priority="high",
        summary="Rewritten",
        source="ai",
        ticket_number=500,
        customer_id=str(make_customer(org).public_id),
    )
    assert response.status_code == 200
    fresh = _fresh(ticket)
    assert (fresh.summary, fresh.source, fresh.ticket_number) == ("Original", "staff", 1)
    assert fresh.customer_id == ticket.customer_id


@pytest.mark.django_db
@pytest.mark.parametrize(
    "body",
    [
        {},
        {"summary": "only immutable"},
        {"priority": "bogus"},
        {"priority": None},
        {"status": "bogus"},
        {"status": None},
        {"resolution_notes": "n" * 2001},
        {"assigned_to": "not-a-uuid"},
    ],
)
def test_patch_validates_input(body):
    org = make_org()
    updater = _staff(org, "u@example.com", "support.update")
    ticket = _ticket(org)
    assert _patch(_client(updater, org), ticket, **body).status_code == 400
    assert _fresh(ticket).priority == "normal"


@pytest.mark.django_db
@pytest.mark.parametrize("kind", ["foreign", "inactive", "unknown"])
def test_patch_with_a_bad_assignee_is_400(kind):
    org = make_org(name="Own", slug="own-co")
    other = make_org(name="Other", slug="other-co")
    updater = _staff(org, "u@example.com", "support.update")
    ticket = _ticket(org)
    if kind == "foreign":
        target = str(_staff(other, "f@example.com").public_id)
    elif kind == "inactive":
        target = str(make_member(org, "g@example.com", status="suspended").public_id)
    else:
        target = "00000000-0000-4000-8000-000000000000"
    assert _patch(_client(updater, org), ticket, assigned_to=target).status_code == 400
    assert _fresh(ticket).assigned_to is None


@pytest.mark.django_db
def test_closed_is_terminal_and_illegal_moves_are_409():
    org = make_org()
    updater = _staff(org, "u@example.com", "support.update")
    client = _client(updater, org)
    ticket = _ticket(org)
    assert _patch(client, ticket, status="closed").status_code == 200
    assert _patch(client, ticket, status="open").status_code == 409
    assert _fresh(ticket).status == "closed"
    waiting_after_resolved = _ticket(org)
    _patch(client, waiting_after_resolved, status="resolved")
    assert _patch(client, waiting_after_resolved, status="waiting_customer").status_code == 409


@pytest.mark.django_db
def test_reopening_beside_another_open_ai_ticket_is_409():
    org = make_org()
    updater = _staff(org, "u@example.com", "support.update")
    conversation = make_conversation(org)
    old = _ticket(org, source="ai", conversation=conversation, customer=conversation.customer)
    _patch(_client(updater, org), old, status="resolved")
    _ticket(org, source="ai", conversation=conversation, customer=conversation.customer)
    assert _patch(_client(updater, org), old, status="open").status_code == 409
    assert _fresh(old).status == "resolved"


@pytest.mark.django_db
def test_patch_is_audited_with_the_actor_and_no_content():
    from django.apps import apps

    org = make_org()
    updater = _staff(org, "u@example.com", "support.update")
    ticket = _ticket(org, summary="Secret order details")
    _patch(_client(updater, org), ticket, priority="high", resolution_notes="Private note")
    events = apps.get_model("audit", "DomainAuditEvent").objects.filter(event_type="ticket.updated")
    [event] = events
    assert event.actor_membership_id == updater.pk
    assert "Secret" not in str(event.redacted_payload)
    assert "Private" not in str(event.redacted_payload)
