"""Staff widget management API (Phase 9 completion) — RED first.

`/api/v1/widget-configs/`: list and retrieve need `agents.view`; create, update and
key rotation need `agents.configure`. Rows are tenant-scoped (another organisation's
widget is a 404). The audit trail records the acting member and never the key.
"""

import uuid

import pytest
from django.apps import apps

from conversations import widget
from core.tests.api_test_helpers import acting_as, make_staff, signed_in_client
from core.tests.factories import make_org, make_published_agent

URL = "/api/v1/widget-configs/"
ORIGIN = "https://shop.example.com"


def _detail(config, action=""):
    return f"{URL}{config.public_id}/{action}"


def _client(org, *keys, email=None):
    member = make_staff(org, email or f"s-{uuid.uuid4().hex[:8]}@example.com", *keys)
    return acting_as(signed_in_client(member.user), org), member


def _events(event_type):
    return list(apps.get_model("audit", "DomainAuditEvent").objects.filter(event_type=event_type))


@pytest.mark.django_db
def test_create_returns_the_public_key_and_audits_the_member():
    org = make_org()
    agent = make_published_agent(org)
    client, member = _client(org, "agents.configure")
    response = client.post(
        URL, {"agent_id": str(agent.public_id), "allowed_origins": [ORIGIN]}, format="json"
    )
    assert response.status_code == 201
    body = response.json()
    assert set(body) == {
        "widget_id",
        "agent_id",
        "widget_key",
        "allowed_origins",
        "is_active",
        "created_at",
        "updated_at",
    }
    assert body["widget_key"].startswith("wk_") and body["is_active"] is True
    assert widget.resolve_config(body["widget_key"], ORIGIN) is not None
    [event] = _events("widget.created")
    assert event.actor_membership_id == member.pk
    assert body["widget_key"] not in str(event.redacted_payload)


@pytest.mark.django_db
@pytest.mark.parametrize(
    "body",
    [
        {"allowed_origins": [ORIGIN]},
        {"agent_id": "AGENT", "allowed_origins": []},
        {"agent_id": "AGENT", "allowed_origins": ["https://*.example.com"]},
        {"agent_id": "AGENT", "allowed_origins": [ORIGIN], "widget_key": "wk_mine"},
        {"agent_id": "not-a-uuid", "allowed_origins": [ORIGIN]},
        {"agent_id": str(uuid.uuid4()), "allowed_origins": [ORIGIN]},
    ],
)
def test_create_validates_input(body):
    org = make_org()
    agent = make_published_agent(org)
    client, _ = _client(org, "agents.configure")
    body = {k: (str(agent.public_id) if v == "AGENT" else v) for k, v in body.items()}
    assert client.post(URL, body, format="json").status_code == 400
    assert apps.get_model("conversations", "WidgetConfig").objects.count() == 0


@pytest.mark.django_db
def test_another_organisations_agent_is_refused_like_an_unknown_one():
    org, other = make_org(), make_org()
    foreign = make_published_agent(other)
    client, _ = _client(org, "agents.configure")
    response = client.post(
        URL, {"agent_id": str(foreign.public_id), "allowed_origins": [ORIGIN]}, format="json"
    )
    assert response.status_code == 400
    assert apps.get_model("conversations", "WidgetConfig").objects.count() == 0


@pytest.mark.django_db
def test_a_second_widget_for_one_agent_is_a_conflict():
    org = make_org()
    agent = make_published_agent(org)
    widget.create_widget_config(agent, allowed_origins=[ORIGIN])
    client, _ = _client(org, "agents.configure")
    response = client.post(
        URL, {"agent_id": str(agent.public_id), "allowed_origins": [ORIGIN]}, format="json"
    )
    assert response.status_code == 409


@pytest.mark.django_db
def test_list_and_retrieve_are_tenant_scoped():
    org, other = make_org(), make_org()
    mine = widget.create_widget_config(make_published_agent(org), allowed_origins=[ORIGIN])
    theirs = widget.create_widget_config(make_published_agent(other), allowed_origins=[ORIGIN])
    client, _ = _client(org, "agents.view")
    listing = client.get(URL).json()
    assert [row["widget_id"] for row in listing["results"]] == [str(mine.public_id)]
    assert client.get(_detail(mine)).status_code == 200
    assert client.get(_detail(theirs)).status_code == 404


@pytest.mark.django_db
def test_update_changes_origins_and_activity_only():
    org = make_org()
    config = widget.create_widget_config(make_published_agent(org), allowed_origins=[ORIGIN])
    client, member = _client(org, "agents.configure")
    response = client.patch(
        _detail(config),
        {"allowed_origins": ["https://other.example.com"], "is_active": False},
        format="json",
    )
    assert response.status_code == 200
    config.refresh_from_db()
    assert config.allowed_origins == ["https://other.example.com"] and config.is_active is False
    assert _events("widget.origins_changed")[0].actor_membership_id == member.pk
    assert _events("widget.deactivated")[0].actor_membership_id == member.pk


@pytest.mark.django_db
@pytest.mark.parametrize(
    "body",
    [{}, {"widget_key": "wk_x"}, {"agent_id": str(uuid.uuid4())}, {"allowed_origins": []}],
)
def test_update_refuses_empty_unknown_and_invalid_bodies(body):
    org = make_org()
    config = widget.create_widget_config(make_published_agent(org), allowed_origins=[ORIGIN])
    client, _ = _client(org, "agents.configure")
    assert client.patch(_detail(config), body, format="json").status_code == 400
    config.refresh_from_db()
    assert config.allowed_origins == [ORIGIN]


@pytest.mark.django_db
def test_rotate_key_returns_a_new_key_and_the_old_one_stops_working():
    org = make_org()
    config = widget.create_widget_config(make_published_agent(org), allowed_origins=[ORIGIN])
    old = config.widget_key
    client, member = _client(org, "agents.configure")
    response = client.post(_detail(config, "rotate-key/"))
    assert response.status_code == 200
    new = response.json()["widget_key"]
    assert new != old
    assert widget.resolve_config(old, ORIGIN) is None
    assert widget.resolve_config(new, ORIGIN) is not None
    [event] = _events("widget.key_rotated")
    assert event.actor_membership_id == member.pk
    assert old not in str(event.redacted_payload) and new not in str(event.redacted_payload)


@pytest.mark.django_db
def test_changes_need_agents_configure_and_reads_need_agents_view():
    org = make_org()
    agent = make_published_agent(org)
    config = widget.create_widget_config(agent, allowed_origins=[ORIGIN])
    viewer, _ = _client(org, "agents.view")
    assert viewer.post(URL, {"agent_id": str(agent.public_id)}, format="json").status_code == 403
    assert viewer.patch(_detail(config), {"is_active": False}, format="json").status_code == 403
    assert viewer.post(_detail(config, "rotate-key/")).status_code == 403
    nobody, _ = _client(org)
    assert nobody.get(URL).status_code == 403
    assert nobody.get(_detail(config)).status_code == 403
    configurer, _ = _client(org, "agents.configure")
    assert configurer.get(URL).status_code == 403


@pytest.mark.django_db
def test_another_organisations_widget_cannot_be_changed_or_rotated():
    org, other = make_org(), make_org()
    theirs = widget.create_widget_config(make_published_agent(other), allowed_origins=[ORIGIN])
    key = theirs.widget_key
    client, _ = _client(org, "agents.configure", "agents.view")
    assert client.patch(_detail(theirs), {"is_active": False}, format="json").status_code == 404
    assert client.post(_detail(theirs, "rotate-key/")).status_code == 404
    theirs.refresh_from_db()
    assert theirs.widget_key == key and theirs.is_active is True


@pytest.mark.django_db
def test_there_is_no_delete_and_anonymous_callers_are_refused():
    from rest_framework.test import APIClient

    org = make_org()
    config = widget.create_widget_config(make_published_agent(org), allowed_origins=[ORIGIN])
    client, _ = _client(org, "agents.configure", "agents.view")
    assert client.delete(_detail(config)).status_code == 405
    assert APIClient().get(URL).status_code in (401, 403)
