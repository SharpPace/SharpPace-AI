"""Task 9.05 — public widget API and Task 9.06 release gate (RED first).

Endpoints under /api/v1/widget/. Every request carries `X-Widget-Key` and a browser
`Origin`; everything after creation also carries the session token in
`X-Widget-Session`. Decisions encoded:

- WA1: a bad key, a missing or disallowed Origin, an inactive widget, and a missing,
  forged, expired or mismatched session are ONE 403 with ONE body (no oracle).
- WA2 (visitor IDOR): a token is bound to (organisation, conversation, visitor hash);
  a token for conversation A cannot read or write conversation B, even in the same
  organisation, nor can another organisation's widget key use it.
- WA3: responses are customer-safe: no staff ids, escalation internals, execution
  ids, lineage, idempotency keys or internal ids.
- WA4: sending needs an Idempotency-Key; a replay returns the original result and the
  Planner is not called twice. Payload cap 4,000 characters.
- WA5: per-IP, per-session and per-organisation write limits, and a turn cap, give 429.
- WA6: a message to an escalated or human-active conversation never reaches the Planner.
- WA7: the customer may confirm resolution (open AI conversations only) or ask for a
  human; neither can be used to resolve or escalate somebody else's conversation.
- WA8: CORS answers only for an allowed origin; the preflight needs no key.
"""

import uuid

import pytest
from django.apps import apps
from django.core.cache import cache
from django.test import override_settings
from rest_framework.test import APIClient

from conversations import orchestration, widget
from conversations.models import Conversation, CustomerRecord, Message
from conversations.orchestration import HANDOVER_MESSAGE
from conversations.planner_client import PlannerUnavailable
from conversations.tests.planner_fakes import FakePlanner, agent_reply
from core.tests.factories import make_org, make_published_agent

ORIGIN = "https://shop.example.com"
BASE = "/api/v1/widget/conversations/"
FORBIDDEN = {"detail": "Forbidden.", "code": "permission_denied"}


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


@pytest.fixture
def shop(db):
    org = make_org()
    config = widget.create_widget_config(make_published_agent(org), allowed_origins=[ORIGIN])
    return config


def _headers(config, *, origin=ORIGIN, key=None, session=None, idem=None):
    headers = {}
    if origin is not None:
        headers["HTTP_ORIGIN"] = origin
    headers["HTTP_X_WIDGET_KEY"] = config.widget_key if key is None else key
    if session:
        headers["HTTP_X_WIDGET_SESSION"] = session
    if idem:
        headers["HTTP_IDEMPOTENCY_KEY"] = idem
    return headers


def _start(config, **body):
    response = APIClient().post(BASE, body, format="json", **_headers(config))
    assert response.status_code == 201, response.content
    return response.json()


def _send(config, started, content="Where is my order?", idem="key-1", **override):
    headers = _headers(config, session=started["session_token"], idem=idem) | override
    return APIClient().post(
        f"{BASE}{started['conversation_id']}/messages/",
        {"content": content},
        format="json",
        **headers,
    )


def _get(config, started, path="messages/", **override):
    headers = _headers(config, session=started["session_token"]) | override
    return APIClient().get(f"{BASE}{started['conversation_id']}/{path}", **headers)


def _conversation(started):
    return Conversation.objects.get(public_id=started["conversation_id"])


def _with_staff(started, status="escalated"):
    Conversation.objects.filter(public_id=started["conversation_id"]).update(
        status=status, ai_paused=True, handling_mode="human_only"
    )


# ===================== creation, key and origin (WA1) ===============================


@pytest.mark.django_db
def test_creates_a_conversation_and_a_bound_session(shop):
    body = _start(shop)
    assert set(body) == {"conversation_id", "session_token", "visitor_token", "expires_in"}
    conversation = _conversation(body)
    assert conversation.organisation_id == shop.organisation_id
    assert conversation.agent_id == shop.agent_id
    assert (conversation.status, conversation.channel) == ("open_ai", "widget")
    claims = widget.read_session_token(body["session_token"])
    assert claims == {
        "org": str(shop.organisation.public_id),
        "conversation": body["conversation_id"],
        "visitor": widget.hash_visitor_token(body["visitor_token"]),
    }
    assert body["expires_in"] > 0


@pytest.mark.django_db
def test_the_visitor_token_is_stored_only_as_a_digest(shop):
    body = _start(shop)
    customer = CustomerRecord.objects.get()
    assert customer.visitor_token_hash == widget.hash_visitor_token(body["visitor_token"])
    assert body["visitor_token"] not in str(customer.__dict__)


@pytest.mark.django_db
def test_a_returning_visitor_keeps_one_customer_record(shop):
    first = _start(shop)
    second = _start(shop, visitor_token=first["visitor_token"])
    assert second["visitor_token"] == first["visitor_token"]
    assert second["conversation_id"] != first["conversation_id"]
    assert CustomerRecord.objects.count() == 1


@pytest.mark.django_db
def test_the_same_visitor_token_in_another_organisation_is_a_separate_customer(shop):
    other = widget.create_widget_config(make_published_agent(make_org()), allowed_origins=[ORIGIN])
    first = _start(shop)
    _start(other, visitor_token=first["visitor_token"])
    assert CustomerRecord.objects.count() == 2


@pytest.mark.django_db
def test_optional_identity_is_stored_trimmed(shop):
    _start(shop, display_name="  Sam  ", email="Sam@Example.com")
    customer = CustomerRecord.objects.get()
    assert (customer.display_name, customer.email) == ("Sam", "sam@example.com")


@pytest.mark.django_db
@pytest.mark.parametrize(
    "body",
    [
        {"visitor_token": "short"},
        {"visitor_token": "x" * 129},
        {"visitor_token": "has space in it 0123456789012345"},
        {"email": "not-an-email"},
        {"display_name": "n" * 256},
    ],
)
def test_creation_validates_input(shop, body):
    response = APIClient().post(BASE, body, format="json", **_headers(shop))
    assert response.status_code == 400
    assert Conversation.objects.count() == 0


@pytest.mark.django_db
@pytest.mark.parametrize(
    "case",
    [
        "no_key",
        "wrong_key",
        "no_origin",
        "bad_origin",
        "lookalike_origin",
        "inactive",
        "rotated_key",
    ],
)
def test_every_widget_refusal_is_the_same_403(shop, case):
    old = shop.widget_key
    headers = _headers(shop)
    if case == "no_key":
        del headers["HTTP_X_WIDGET_KEY"]
    elif case == "wrong_key":
        headers["HTTP_X_WIDGET_KEY"] = "wk_" + "z" * 43
    elif case == "no_origin":
        del headers["HTTP_ORIGIN"]
    elif case == "bad_origin":
        headers["HTTP_ORIGIN"] = "https://evil.example.com"
    elif case == "lookalike_origin":
        headers["HTTP_ORIGIN"] = "https://shop.example.com.evil.com"
    elif case == "inactive":
        widget.set_active(shop, False)
    else:
        widget.rotate_widget_key(shop)
        headers["HTTP_X_WIDGET_KEY"] = old
    response = APIClient().post(BASE, {}, format="json", **headers)
    assert response.status_code == 403
    assert response.json() == FORBIDDEN
    assert Conversation.objects.count() == 0


@pytest.mark.django_db
def test_the_key_of_one_organisation_cannot_be_used_from_anothers_origin(shop):
    other = widget.create_widget_config(
        make_published_agent(make_org()), allowed_origins=["https://other.example.com"]
    )
    response = APIClient().post(BASE, {}, format="json", **_headers(other, origin=ORIGIN))
    assert response.status_code == 403


# ===================== session binding and IDOR (WA2) ====================================


@pytest.mark.django_db
@pytest.mark.parametrize("path", ["messages/"])
def test_a_missing_or_garbage_session_is_403(shop, path):
    started = _start(shop)
    for session in (None, "", "garbage", started["session_token"][:-3] + "abc"):
        headers = _headers(shop, session=session)
        response = APIClient().get(f"{BASE}{started['conversation_id']}/{path}", **headers)
        assert response.status_code == 403 and response.json() == FORBIDDEN


@pytest.mark.django_db
def test_a_token_for_conversation_a_cannot_read_or_post_to_conversation_b(shop, planner):
    a, b = _start(shop), _start(shop)
    _send(shop, b, "private to b", idem="b-1")
    swapped = {**b, "session_token": a["session_token"]}
    response = _get(shop, swapped)
    assert response.status_code == 403 and response.json() == FORBIDDEN
    post = _send(shop, swapped, "leak", idem="a-1")
    assert post.status_code == 403 and post.json() == FORBIDDEN
    assert not Message.objects.filter(content="leak").exists()
    assert planner.calls[0]["message"] == "private to b"
    assert len(planner.calls) == 1


@pytest.mark.django_db
def test_a_token_for_an_unknown_conversation_looks_the_same(shop):
    started = _start(shop)
    ghost = {**started, "conversation_id": str(uuid.uuid4())}
    response = _get(shop, ghost)
    assert response.status_code == 403 and response.json() == FORBIDDEN


@pytest.mark.django_db
def test_another_organisations_key_cannot_use_the_session(shop):
    other = widget.create_widget_config(make_published_agent(make_org()), allowed_origins=[ORIGIN])
    started = _start(shop)
    response = _get(other, started)
    assert response.status_code == 403 and response.json() == FORBIDDEN


@pytest.mark.django_db
def test_a_disallowed_origin_with_a_valid_session_is_403(shop):
    started = _start(shop)
    response = _get(shop, started, HTTP_ORIGIN="https://evil.example.com")
    assert response.status_code == 403 and response.json() == FORBIDDEN


@pytest.mark.django_db
def test_an_expired_session_is_403(shop):
    started = _start(shop)
    with override_settings(WIDGET_SESSION_TTL_S=-1):
        assert _get(shop, started).status_code == 403


@pytest.mark.django_db
def test_a_session_whose_visitor_no_longer_matches_is_403(shop):
    started = _start(shop)
    CustomerRecord.objects.update(visitor_token_hash=widget.hash_visitor_token("x" * 40))
    assert _get(shop, started).status_code == 403


@pytest.mark.django_db
def test_an_anonymised_customer_loses_access(shop):
    from django.utils import timezone

    started = _start(shop)
    CustomerRecord.objects.update(anonymised_at=timezone.now())
    assert _get(shop, started).status_code == 403


# ===================== reading messages (WA3) ===============================================


@pytest.mark.django_db
def test_messages_are_customer_safe_and_oldest_first(shop, planner):
    started = _start(shop)
    _send(shop, started)
    conversation = _conversation(started)
    staff = apps.get_model("organisations", "OrganisationMembership")
    del staff  # staff reply is added below through the service layer
    from conversations import services

    member = _member(shop.organisation)
    services.escalate_conversation(conversation)
    services.staff_reply(conversation, actor=member, content="Hi, I can help.")
    body = _get(shop, started).json()
    assert [m["sequence_number"] for m in body["results"]] == [1, 2, 3]
    assert [m["sender_type"] for m in body["results"]] == ["customer", "agent", "staff"]
    for item in body["results"]:
        assert set(item) == {
            "message_id",
            "sequence_number",
            "sender_type",
            "content",
            "created_at",
            "citations",
        }
    assert body["results"][1]["citations"] == [{"label": "S1", "display_title": "Shipping policy"}]
    text = str(body)
    for internal in ("root_execution", "idempotency", "sender_id", "correlation", "agent_version"):
        assert internal not in text
    assert str(member.public_id) not in text
    assert member.user.email not in text


def _member(org):
    from core.tests.factories import make_membership

    return make_membership(org)


@pytest.mark.django_db
def test_messages_are_paginated(shop, planner):
    started = _start(shop)
    conversation = _conversation(started)
    from conversations import services

    for i in range(25):
        services.append_message(conversation, sender_type="customer", content=f"m{i}")
    first = _get(shop, started).json()
    assert first["count"] == 25 and len(first["results"]) == 20
    second = APIClient().get(first["next"], **_headers(shop, session=started["session_token"]))
    assert len(second.json()["results"]) == 5


@pytest.mark.django_db
def test_a_finished_conversation_can_still_be_read(shop):
    started = _start(shop)
    Conversation.objects.update(status="closed", resolution_signal="inactive_closed")
    assert _get(shop, started).status_code == 200


# ===================== sending (WA4, WA6) ====================================================


@pytest.mark.django_db
def test_a_message_is_answered_and_returns_a_safe_envelope(shop, planner):
    started = _start(shop)
    response = _send(shop, started)
    assert response.status_code == 201
    body = response.json()
    assert set(body) == {"status", "conversation_status", "message", "replies"}
    assert (body["status"], body["conversation_status"]) == ("answered", "ai")
    assert body["message"]["content"] == "Where is my order?"
    assert body["replies"][0]["content"] == "Your order shipped yesterday."
    assert body["replies"][0]["sender_type"] == "agent"
    assert "root_execution" not in str(body)
    assert len(planner.calls) == 1


@pytest.mark.django_db
def test_a_replay_returns_the_original_with_200_and_no_second_ai_call(shop, planner):
    started = _start(shop)
    first = _send(shop, started)
    again = _send(shop, started, content="changed")
    assert (first.status_code, again.status_code) == (201, 200)
    assert again.json()["message"]["message_id"] == first.json()["message"]["message_id"]
    assert again.json()["replies"] == first.json()["replies"]
    assert len(planner.calls) == 1
    assert Message.objects.filter(conversation__public_id=started["conversation_id"]).count() == 2


@pytest.mark.django_db
@pytest.mark.parametrize("idem", [None, "", "has space", "x" * 121])
def test_the_idempotency_key_is_required(shop, planner, idem):
    started = _start(shop)
    headers = _headers(shop, session=started["session_token"])
    if idem is not None:
        headers["HTTP_IDEMPOTENCY_KEY"] = idem
    response = APIClient().post(
        f"{BASE}{started['conversation_id']}/messages/", {"content": "hi"}, format="json", **headers
    )
    assert response.status_code == 400
    assert planner.calls == []


@pytest.mark.django_db
@pytest.mark.parametrize("content", ["", "   ", "a" * 4001, None, 5, ["x"]])
def test_the_content_is_bounded_and_must_be_text(shop, planner, content):
    started = _start(shop)
    response = _send(shop, started, content=content)
    assert response.status_code == 400
    assert planner.calls == []
    assert not Message.objects.exists()


@pytest.mark.django_db
def test_a_message_of_exactly_4000_characters_is_accepted(shop, planner):
    started = _start(shop)
    assert _send(shop, started, content="a" * 4000).status_code == 201


@pytest.mark.django_db
@pytest.mark.parametrize("status", ["escalated", "human_active"])
def test_a_conversation_with_staff_never_reaches_the_planner(shop, planner, status):
    started = _start(shop)
    _with_staff(started, status)
    response = _send(shop, started)
    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "with_staff" and body["replies"] == []
    assert body["conversation_status"] == (
        "waiting_for_staff" if status == "escalated" else "with_staff"
    )
    assert planner.calls == []
    assert Message.objects.filter(conversation__public_id=started["conversation_id"]).count() == 1


@pytest.mark.django_db
def test_a_failing_planner_hands_over_with_the_fixed_text_and_leaks_nothing(shop, monkeypatch):
    fake = FakePlanner(error=PlannerUnavailable("db password is hunter2 at /srv/internal"))
    monkeypatch.setattr(orchestration, "get_planner_client", lambda: fake)
    started = _start(shop)
    response = _send(shop, started)
    body = response.json()
    assert body["status"] == "handed_over" and body["conversation_status"] == "waiting_for_staff"
    assert body["replies"][0]["content"] == HANDOVER_MESSAGE
    assert body["replies"][0]["sender_type"] == "system"
    assert "hunter2" not in response.content.decode()


@pytest.mark.django_db
def test_an_escalating_answer_shows_the_answer_then_the_handover(shop, monkeypatch):
    fake = FakePlanner(
        agent_reply(
            "Let me get a colleague.", escalation_required=True, escalation_reason="uncertain"
        )
    )
    monkeypatch.setattr(orchestration, "get_planner_client", lambda: fake)
    started = _start(shop)
    body = _send(shop, started).json()
    assert [r["sender_type"] for r in body["replies"]] == ["agent", "system"]
    assert body["replies"][1]["content"] == HANDOVER_MESSAGE


@pytest.mark.django_db
def test_a_returning_customer_on_a_resolved_conversation_is_answered_again(shop, planner):
    started = _start(shop)
    _send(shop, started)
    Conversation.objects.update(
        status="resolved", resolution_signal="staff_resolved", resolved_at=_now()
    )
    body = _send(shop, started, idem="key-2").json()
    assert body["status"] == "answered" and body["conversation_status"] == "ai"


def _now():
    from django.utils import timezone

    return timezone.now()


# ===================== rate limits and turn cap (WA5) ============================================


LIMITS = {"ip": (1000, 60), "session": (1000, 60), "org": (1000, 60)}


@pytest.mark.django_db
@pytest.mark.parametrize("tier", ["ip", "session", "org"])
def test_each_write_tier_returns_429_with_retry_after(shop, planner, tier):
    started = _start(shop)
    limits = {**LIMITS, tier: (2, 60)}
    with override_settings(WIDGET_RATE_LIMITS=limits):
        cache.clear()
        assert _send(shop, started, idem="k1").status_code == 201
        assert _send(shop, started, idem="k2").status_code == 201
        refused = _send(shop, started, idem="k3")
    assert refused.status_code == 429
    assert refused.json()["code"] == "rate_limited"
    assert refused["Retry-After"] == "60"
    assert len(planner.calls) == 2


@pytest.mark.django_db
def test_conversation_creation_is_rate_limited_per_ip_and_org(shop):
    with override_settings(WIDGET_RATE_LIMITS={**LIMITS, "ip": (2, 60)}):
        cache.clear()
        APIClient().post(BASE, {}, format="json", **_headers(shop))
        APIClient().post(BASE, {}, format="json", **_headers(shop))
        assert APIClient().post(BASE, {}, format="json", **_headers(shop)).status_code == 429
    with override_settings(WIDGET_RATE_LIMITS={**LIMITS, "org": (1, 60)}):
        cache.clear()
        APIClient().post(BASE, {}, format="json", **_headers(shop))
        assert APIClient().post(BASE, {}, format="json", **_headers(shop)).status_code == 429


@pytest.mark.django_db
def test_another_organisation_has_its_own_budget(shop):
    other = widget.create_widget_config(make_published_agent(make_org()), allowed_origins=[ORIGIN])
    with override_settings(WIDGET_RATE_LIMITS={**LIMITS, "org": (1, 60)}):
        cache.clear()
        assert APIClient().post(BASE, {}, format="json", **_headers(shop)).status_code == 201
        assert APIClient().post(BASE, {}, format="json", **_headers(other)).status_code == 201


@pytest.mark.django_db
def test_reads_are_not_counted_against_the_write_limits(shop):
    started = _start(shop)
    with override_settings(WIDGET_RATE_LIMITS={"ip": (1, 60), "session": (1, 60), "org": (1, 60)}):
        cache.clear()
        for _ in range(5):
            assert _get(shop, started).status_code == 200


@pytest.mark.django_db
def test_the_turn_cap_stops_a_runaway_conversation(shop, planner):
    started = _start(shop)
    with override_settings(WIDGET_MAX_TURNS=2):
        assert _send(shop, started, idem="k1").status_code == 201
        assert _send(shop, started, idem="k2").status_code == 201
        refused = _send(shop, started, idem="k3")
        assert refused.status_code == 429
        assert _send(shop, started, idem="k1").status_code == 200  # a replay is still served
    assert len(planner.calls) == 2


# ===================== confirm resolution and request human (WA7) =================================


def _post(config, started, action, **override):
    headers = _headers(config, session=started["session_token"]) | override
    return APIClient().post(
        f"{BASE}{started['conversation_id']}/{action}/", {}, format="json", **headers
    )


@pytest.mark.django_db
def test_the_customer_can_confirm_resolution(shop, planner):
    started = _start(shop)
    _send(shop, started)
    response = _post(shop, started, "confirm-resolution")
    assert response.status_code == 200
    assert response.json() == {"conversation_status": "resolved"}
    conversation = _conversation(started)
    assert (conversation.status, conversation.resolution_signal) == (
        "resolved",
        "customer_confirmed",
    )
    assert conversation.resolved_at is not None


@pytest.mark.django_db
@pytest.mark.parametrize("status", ["escalated", "human_active", "resolved", "closed"])
def test_confirmation_is_only_for_conversations_the_ai_is_handling(shop, status):
    started = _start(shop)
    if status in ("escalated", "human_active"):
        _with_staff(started, status)
    else:
        Conversation.objects.update(
            status=status,
            resolution_signal="staff_resolved" if status == "resolved" else "inactive_closed",
            resolved_at=_now() if status == "resolved" else None,
        )
    assert _post(shop, started, "confirm-resolution").status_code == 409
    assert _conversation(started).status == status


@pytest.mark.django_db
def test_requesting_a_human_escalates_with_a_safe_message(shop, planner):
    started = _start(shop)
    response = _post(shop, started, "request-human")
    assert response.status_code == 200
    body = response.json()
    assert body["conversation_status"] == "waiting_for_staff"
    assert [m["content"] for m in body["replies"]] == [HANDOVER_MESSAGE]
    conversation = _conversation(started)
    assert (conversation.status, conversation.ai_paused) == ("escalated", True)
    escalation = apps.get_model("support", "HumanEscalation").objects.get()
    assert escalation.reason == "customer_request"
    assert planner.calls == []


@pytest.mark.django_db
def test_requesting_a_human_twice_adds_nothing(shop):
    started = _start(shop)
    _post(shop, started, "request-human")
    again = _post(shop, started, "request-human")
    assert again.status_code == 200
    assert apps.get_model("support", "HumanEscalation").objects.count() == 1
    assert Message.objects.filter(sender_type="system").count() == 1


@pytest.mark.django_db
def test_requesting_a_human_on_a_resolved_conversation_is_a_conflict(shop):
    started = _start(shop)
    Conversation.objects.update(
        status="resolved", resolution_signal="staff_resolved", resolved_at=_now()
    )
    assert _post(shop, started, "request-human").status_code == 409


@pytest.mark.django_db
@pytest.mark.parametrize("action", ["confirm-resolution", "request-human"])
def test_actions_need_the_session_and_cannot_cross_conversations(shop, action):
    a, b = _start(shop), _start(shop)
    swapped = {**b, "session_token": a["session_token"]}
    assert _post(shop, swapped, action).status_code == 403
    assert _post(shop, b, action, HTTP_X_WIDGET_SESSION="").status_code == 403
    assert _conversation(b).status == "open_ai"


@pytest.mark.django_db
@pytest.mark.parametrize("action", ["confirm-resolution", "request-human"])
def test_actions_are_rate_limited_per_session(shop, action):
    started = _start(shop)
    with override_settings(WIDGET_RATE_LIMITS={**LIMITS, "session": (1, 60)}):
        cache.clear()
        _post(shop, started, action)
        assert _post(shop, started, action).status_code == 429


# ===================== CORS and methods (WA8) ======================================================


@pytest.mark.django_db
def test_an_allowed_origin_gets_cors_headers(shop):
    response = APIClient().post(BASE, {}, format="json", **_headers(shop))
    assert response["Access-Control-Allow-Origin"] == ORIGIN
    assert "Origin" in response["Vary"]
    assert "Access-Control-Allow-Credentials" not in response


@pytest.mark.django_db
def test_a_refused_request_gets_no_cors_headers(shop):
    response = APIClient().post(
        BASE, {}, format="json", **_headers(shop, origin="https://evil.example.com")
    )
    assert response.status_code == 403
    assert "Access-Control-Allow-Origin" not in response


@pytest.mark.django_db
def test_the_preflight_answers_for_an_active_origin_only(shop):
    allowed = APIClient().options(
        BASE,
        HTTP_ORIGIN=ORIGIN,
        HTTP_ACCESS_CONTROL_REQUEST_METHOD="POST",
        HTTP_ACCESS_CONTROL_REQUEST_HEADERS="x-widget-key,content-type",
    )
    assert allowed.status_code == 204
    assert allowed["Access-Control-Allow-Origin"] == ORIGIN
    assert "X-Widget-Key" in allowed["Access-Control-Allow-Headers"]
    assert "Idempotency-Key" in allowed["Access-Control-Allow-Headers"]
    assert "X-Widget-Session" in allowed["Access-Control-Allow-Headers"]
    denied = APIClient().options(BASE, HTTP_ORIGIN="https://evil.example.com")
    assert denied.status_code == 403
    assert "Access-Control-Allow-Origin" not in denied


@pytest.mark.django_db
@pytest.mark.parametrize("method", ["put", "patch", "delete"])
def test_only_the_documented_methods_exist(shop, method):
    started = _start(shop)
    headers = _headers(shop, session=started["session_token"])
    response = getattr(APIClient(), method)(
        f"{BASE}{started['conversation_id']}/messages/", **headers
    )
    assert response.status_code in (403, 405)


@pytest.mark.django_db
def test_a_staff_session_cookie_is_never_accepted_on_the_widget(shop):
    from core.tests.api_test_helpers import make_owner, signed_in_client

    owner = make_owner(shop.organisation, "owner@example.com")
    client = signed_in_client(owner.user)
    response = client.post(
        BASE, {}, format="json", **_headers(shop, origin="https://evil.example.com")
    )
    assert response.status_code == 403
