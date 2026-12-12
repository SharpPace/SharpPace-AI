"""Task 9.06 — Phase 9 security release gate.

End-to-end checks across the widget, orchestration and staff APIs that the per-task
files do not already pin down:

- G1 cross-tenant: another organisation's staff cannot list, read or act on this
  organisation's conversations, tickets or escalations (404, never 403, never data).
- G2 visitor isolation through the real HTTP path, including a concurrent replay.
- G3 data minimisation: staff-only notes, escalation internals and lineage never
  reach a customer, and the widget key is never echoed by any response.
- G4 handover lock end to end: after a human takes over, the planner is not reached,
  and a staff reply is what the customer sees.
- G5 a failing planner never leaks its error text to the customer.
"""

import threading

import pytest
from django.apps import apps
from django.core.cache import cache
from django.db import connection
from rest_framework.test import APIClient

from conversations import orchestration, services, widget
from conversations.models import Conversation, Message
from conversations.planner_client import PlannerUnavailable
from conversations.tests.planner_fakes import FakePlanner
from core.tests.api_test_helpers import (
    CONVERSATIONS_URL,
    ESCALATIONS_URL,
    TICKETS_URL,
    acting_as,
    conversation_url,
    escalation_url,
    make_staff,
    signed_in_client,
    ticket_url,
)
from core.tests.factories import make_org, make_published_agent
from support import services as support_services

ORIGIN = "https://shop.example.com"
BASE = "/api/v1/widget/conversations/"


@pytest.fixture(autouse=True)
def _clean_cache():
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def planner(monkeypatch):
    fake = FakePlanner()
    monkeypatch.setattr(orchestration, "get_planner_client", lambda: fake)
    return fake


def _shop():
    return widget.create_widget_config(make_published_agent(make_org()), allowed_origins=[ORIGIN])


def _headers(config, session=None, idem=None):
    headers = {"HTTP_ORIGIN": ORIGIN, "HTTP_X_WIDGET_KEY": config.widget_key}
    if session:
        headers["HTTP_X_WIDGET_SESSION"] = session
    if idem:
        headers["HTTP_IDEMPOTENCY_KEY"] = idem
    return headers


def _start(config):
    response = APIClient().post(BASE, {}, format="json", **_headers(config))
    assert response.status_code == 201
    return response.json()


def _send(config, started, content, idem):
    return APIClient().post(
        f"{BASE}{started['conversation_id']}/messages/",
        {"content": content},
        format="json",
        **_headers(config, started["session_token"], idem),
    )


def _staff_client(org, *keys):
    member = make_staff(org, f"staff-{org.public_id}@example.com", *keys)
    return acting_as(signed_in_client(member.user), org), member


# ===================== G1 cross-tenant ==========================================================


@pytest.mark.django_db
def test_another_organisations_staff_cannot_see_or_touch_a_conversation_ticket_or_escalation(
    planner,
):
    shop = _shop()
    started = _start(shop)
    _send(shop, started, "hello", "k1")
    conversation = Conversation.objects.get(public_id=started["conversation_id"])
    escalation, _ = support_services.open_escalation(conversation, trigger="customer_request")
    owner = make_staff(conversation.organisation, "owner-of-shop@example.com")
    ticket = support_services.create_staff_ticket(
        organisation=conversation.organisation,
        actor=owner,
        summary="Refund query",
        conversation=conversation,
    )

    outsider_org = make_org()
    client, _ = _staff_client(
        outsider_org,
        "support.view",
        "support.update",
        "conversations.view",
        "conversations.reply",
        "conversations.assign",
        "conversations.close",
        "escalations.view",
        "escalations.assign",
        "escalations.resolve",
    )
    paths = [
        conversation_url(conversation.public_id),
        conversation_url(conversation.public_id, "messages/"),
        escalation_url(escalation.public_id),
        ticket_url(ticket.public_id),
    ]
    for path in paths:
        response = client.get(path)
        assert response.status_code in (403, 404), path
        assert "hello" not in response.content.decode(), path
    for list_url in (CONVERSATIONS_URL, ESCALATIONS_URL, TICKETS_URL):
        response = client.get(list_url)
        assert response.status_code in (200, 403), list_url
        assert str(conversation.public_id) not in response.content.decode(), list_url
    reply = client.post(
        conversation_url(conversation.public_id, "reply/"), {"content": "hijack"}, format="json"
    )
    assert reply.status_code in (403, 404)
    assert not Message.objects.filter(content="hijack").exists()


@pytest.mark.django_db
def test_a_widget_session_never_works_against_the_staff_api(planner):
    shop = _shop()
    started = _start(shop)
    response = APIClient().get(
        conversation_url(started["conversation_id"]),
        HTTP_X_WIDGET_SESSION=started["session_token"],
        HTTP_X_WIDGET_KEY=shop.widget_key,
        HTTP_ORIGIN=ORIGIN,
    )
    assert response.status_code in (401, 403)


# ===================== G2 visitor isolation and replay =========================================


@pytest.mark.django_db(transaction=True)
def test_concurrent_replays_of_one_widget_message_reach_the_planner_once(planner):
    shop = _shop()
    started = _start(shop)
    statuses, errors = [], []

    def send():
        try:
            statuses.append(_send(shop, started, "where is my order", "same-key").status_code)
        except Exception as exc:  # noqa: BLE001 - surfaced below
            errors.append(exc)
        finally:
            connection.close()

    threads = [threading.Thread(target=send) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []
    assert set(statuses) <= {200, 201}
    assert len(planner.calls) == 1
    customer = Message.objects.filter(
        conversation__public_id=started["conversation_id"], sender_type="customer"
    )
    assert customer.count() == 1
    numbers = list(
        Message.objects.filter(conversation__public_id=started["conversation_id"])
        .order_by("sequence_number")
        .values_list("sequence_number", flat=True)
    )
    assert numbers == list(range(1, len(numbers) + 1))


@pytest.mark.django_db
def test_two_visitors_of_one_shop_cannot_read_each_others_messages(planner):
    shop = _shop()
    alice, bob = _start(shop), _start(shop)
    _send(shop, alice, "my card ends 1234", "a1")
    swapped = APIClient().get(
        f"{BASE}{alice['conversation_id']}/messages/", **_headers(shop, bob["session_token"])
    )
    assert swapped.status_code == 403
    assert "1234" not in swapped.content.decode()
    own = APIClient().get(
        f"{BASE}{bob['conversation_id']}/messages/", **_headers(shop, bob["session_token"])
    )
    assert own.json()["count"] == 0


# ===================== G3 data minimisation =======================================================


@pytest.mark.django_db
def test_staff_notes_and_escalation_internals_never_reach_the_customer(planner):
    shop = _shop()
    started = _start(shop)
    _send(shop, started, "I want a human", "k1")
    conversation = Conversation.objects.get(public_id=started["conversation_id"])
    escalation, _ = support_services.open_escalation(
        conversation, trigger="sensitive", note="INTERNAL: customer is a repeat chargeback risk"
    )
    member = (
        apps.get_model("organisations", "OrganisationMembership")
        .objects.filter(organisation=conversation.organisation)
        .first()
    )
    del member
    messages = APIClient().get(
        f"{BASE}{started['conversation_id']}/messages/", **_headers(shop, started["session_token"])
    )
    body = messages.content.decode()
    for secret in (
        "chargeback",
        "INTERNAL",
        str(escalation.public_id),
        shop.widget_key,
        "root_execution_id",
        "idempotency_key",
        "correlation_id",
        "sender_membership",
    ):
        assert secret not in body, secret
    sent = _send(shop, started, "still there?", "k2")
    assert sent.status_code == 201
    for secret in ("chargeback", "INTERNAL", shop.widget_key, str(escalation.public_id)):
        assert secret not in sent.content.decode(), secret


@pytest.mark.django_db
def test_the_widget_key_is_not_in_the_audit_trail(planner):
    shop = _shop()
    widget.rotate_widget_key(shop)
    started = _start(shop)
    _send(shop, started, "hello", "k1")
    events = apps.get_model("audit", "DomainAuditEvent").objects.all()
    blob = " ".join(f"{e.entity_ref} {e.redacted_payload}" for e in events)
    assert shop.widget_key not in blob
    assert started["session_token"] not in blob
    assert started["visitor_token"] not in blob
    assert "hello" not in blob  # message content is not audited


# ===================== G4 handover lock, end to end ===============================================


@pytest.mark.django_db
def test_after_a_human_takes_over_the_planner_is_not_reached_and_the_staff_reply_is_shown(planner):
    shop = _shop()
    started = _start(shop)
    _send(shop, started, "I need help", "k1")
    conversation = Conversation.objects.get(public_id=started["conversation_id"])
    client_calls = len(planner.calls)
    escalation, _ = support_services.open_escalation(conversation, trigger="customer_request")
    member = make_staff(conversation.organisation, "agent1@example.com")
    services.transition_conversation(conversation, "human_active", actor=member, assigned_to=member)
    services.staff_reply(conversation, actor=member, content="Hi, I am Sam from support.")
    after = _send(shop, started, "thanks", "k2")
    assert after.json()["status"] == "with_staff"
    assert len(planner.calls) == client_calls
    listing = (
        APIClient()
        .get(
            f"{BASE}{started['conversation_id']}/messages/",
            **_headers(shop, started["session_token"]),
        )
        .json()
    )
    assert [m["sender_type"] for m in listing["results"]][-2:] == ["staff", "customer"]
    assert listing["results"][-2]["content"] == "Hi, I am Sam from support."
    assert escalation.public_id is not None


# ===================== G5 failure never leaks ======================================================


@pytest.mark.django_db
@pytest.mark.parametrize(
    "error",
    [
        PlannerUnavailable("connect to 10.0.3.7:8443 failed"),
        RuntimeError("Traceback: /srv/app/secret.py line 3, key=sk-live-123"),
    ],
)
def test_a_planner_failure_never_leaks_its_error_text(monkeypatch, error):
    monkeypatch.setattr(orchestration, "get_planner_client", lambda: FakePlanner(error=error))
    shop = _shop()
    started = _start(shop)
    response = _send(shop, started, "hi", "k1")
    body = response.content.decode()
    for leak in ("10.0.3.7", "secret.py", "sk-live", "Traceback", "8443"):
        assert leak not in body
    assert response.json()["status"] == "handed_over"
