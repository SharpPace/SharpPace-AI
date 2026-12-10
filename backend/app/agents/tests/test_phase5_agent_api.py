"""Task 5.05 — agent API (RED).

Written before the code exists (CLAUDE.md section 4, step 4). Expected to fail until
the code in docs/engineering/proposals/phase-05-consolidated-proposal.md is
incorporated.

Encoded decisions:
- Lifecycle services from 4.03 raise DomainValidationError, which maps to 400
  (validation_error). Invalid agent transitions therefore return 400, not 409. The
  approved 4.03 behaviour is kept; 409 is reserved for uniqueness and ownership clashes.
- O-3: resume is exposed (permission agents.pause).
- Configuration changes go through versions (4.02), never through PATCH.
"""

import pytest
from django.apps import apps

from core.tests.api_test_helpers import (
    AGENTS_URL,
    acting_as,
    agent_url,
    grant_permission,
    make_member,
    make_org,
    make_owner,
    signed_in_client,
)

VALID_CONFIGURATION = {
    "schema_version": 1,
    "instructions": "Answer order questions politely.",
    "response": {},
}


def _agent_model():
    return apps.get_model("agents", "Agent")


def _make_agent(org, name="Order Helper", status="draft"):
    return _agent_model().objects.create(organisation=org, name=name, status=status)


def _publish_one_version(org, actor_user, agent):
    """Create a draft version through the API and publish it. Returns the version id."""
    client = acting_as(signed_in_client(actor_user), org)
    created = client.post(
        agent_url(agent.public_id, "versions/"),
        {"configuration": VALID_CONFIGURATION},
        format="json",
    )
    version_id = created.json()["version_id"]
    response = client.post(agent_url(agent.public_id, f"versions/{version_id}/publish/"))
    assert response.status_code == 200, response.content
    return version_id


# --- create and list ----------------------------------------------------------------


@pytest.mark.django_db
def test_create_agent_returns_201_in_draft_status():
    org = make_org()
    owner = make_owner(org, "owner@example.com")

    response = acting_as(signed_in_client(owner.user), org).post(
        AGENTS_URL,
        {"name": "Order Helper", "description": "Answers order questions."},
        format="json",
    )

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "draft"
    assert body["name"] == "Order Helper"
    assert _agent_model().objects.get(public_id=body["agent_id"]).organisation == org


@pytest.mark.django_db
def test_create_agent_ignores_a_forged_status_and_organisation():
    org = make_org(name="Own", slug="own-co")
    other = make_org(name="Other", slug="other-co")
    owner = make_owner(org, "owner@example.com")

    response = acting_as(signed_in_client(owner.user), org).post(
        AGENTS_URL,
        {"name": "Forged", "status": "published", "organisation": str(other.public_id)},
        format="json",
    )

    agent = _agent_model().objects.get(public_id=response.json()["agent_id"])
    assert agent.status == "draft"
    assert agent.organisation == org


@pytest.mark.django_db
def test_create_agent_requires_agents_create():
    org = make_org()
    viewer = make_member(org, "viewer@example.com")
    grant_permission(org, viewer, "agents.view")

    response = acting_as(signed_in_client(viewer.user), org).post(
        AGENTS_URL, {"name": "Nope"}, format="json"
    )

    assert response.status_code == 403


@pytest.mark.django_db
def test_create_agent_rejects_a_duplicate_name_in_the_tenant():
    org = make_org()
    owner = make_owner(org, "owner@example.com")
    _make_agent(org, name="Order Helper")

    response = acting_as(signed_in_client(owner.user), org).post(
        AGENTS_URL, {"name": "Order Helper"}, format="json"
    )

    assert response.status_code == 409
    assert response.json()["code"] == "conflict"


@pytest.mark.django_db
def test_create_agent_rejects_a_blank_name():
    org = make_org()
    owner = make_owner(org, "owner@example.com")

    response = acting_as(signed_in_client(owner.user), org).post(
        AGENTS_URL, {"name": ""}, format="json"
    )

    assert response.status_code == 400
    assert "name" in response.json()


@pytest.mark.django_db
def test_list_agents_excludes_other_tenants_and_is_paginated():
    org = make_org(name="Own", slug="own-co")
    other = make_org(name="Other", slug="other-co")
    viewer = make_member(org, "viewer@example.com")
    grant_permission(org, viewer, "agents.view")
    _make_agent(org, name="Mine")
    _make_agent(other, name="Theirs")

    response = acting_as(signed_in_client(viewer.user), org).get(AGENTS_URL)

    assert response.status_code == 200
    body = response.json()
    assert {"count", "results"} <= set(body)
    names = {row["name"] for row in body["results"]}
    assert names == {"Mine"}


@pytest.mark.django_db
def test_list_agents_requires_agents_view():
    org = make_org()
    plain = make_member(org, "plain@example.com")

    response = acting_as(signed_in_client(plain.user), org).get(AGENTS_URL)

    assert response.status_code == 403


# --- retrieve and update ------------------------------------------------------------


@pytest.mark.django_db
def test_retrieve_agent_in_the_active_tenant():
    org = make_org()
    viewer = make_member(org, "viewer@example.com")
    grant_permission(org, viewer, "agents.view")
    agent = _make_agent(org)

    response = acting_as(signed_in_client(viewer.user), org).get(agent_url(agent.public_id))

    assert response.status_code == 200
    assert response.json()["agent_id"] == str(agent.public_id)


@pytest.mark.django_db
def test_retrieve_agent_of_another_tenant_is_404():
    org = make_org(name="Own", slug="own-co")
    other = make_org(name="Other", slug="other-co")
    viewer = make_member(org, "viewer@example.com")
    grant_permission(org, viewer, "agents.view")
    foreign = _make_agent(other, name="Foreign")

    response = acting_as(signed_in_client(viewer.user), org).get(agent_url(foreign.public_id))

    assert response.status_code == 404
    assert response.json()["code"] == "not_found"


@pytest.mark.django_db
def test_update_agent_name_requires_agents_configure():
    org = make_org()
    viewer = make_member(org, "viewer@example.com")
    grant_permission(org, viewer, "agents.view")
    agent = _make_agent(org)

    response = acting_as(signed_in_client(viewer.user), org).patch(
        agent_url(agent.public_id), {"name": "Renamed"}, format="json"
    )

    assert response.status_code == 403
    agent.refresh_from_db()
    assert agent.name == "Order Helper"


@pytest.mark.django_db
def test_update_agent_name_and_description_with_agents_configure():
    org = make_org()
    owner = make_owner(org, "owner@example.com")
    agent = _make_agent(org)

    response = acting_as(signed_in_client(owner.user), org).patch(
        agent_url(agent.public_id), {"name": "Renamed", "description": "New"}, format="json"
    )

    assert response.status_code == 200
    agent.refresh_from_db()
    assert agent.name == "Renamed"
    assert agent.description == "New"


@pytest.mark.django_db
def test_update_agent_ignores_status_and_active_version_in_the_payload():
    org = make_org()
    owner = make_owner(org, "owner@example.com")
    agent = _make_agent(org)

    response = acting_as(signed_in_client(owner.user), org).patch(
        agent_url(agent.public_id),
        {"status": "published", "active_version": None},
        format="json",
    )

    assert response.status_code == 200

    agent.refresh_from_db()
    assert agent.status == "draft"


# --- versions -----------------------------------------------------------------------


@pytest.mark.django_db
def test_create_version_returns_201_with_a_draft_publication_status():
    org = make_org()
    owner = make_owner(org, "owner@example.com")
    agent = _make_agent(org)

    response = acting_as(signed_in_client(owner.user), org).post(
        agent_url(agent.public_id, "versions/"),
        {"configuration": VALID_CONFIGURATION},
        format="json",
    )

    assert response.status_code == 201
    body = response.json()
    assert body["publication_status"] == "draft"
    assert body["version_number"] == 1


@pytest.mark.django_db
def test_create_version_with_an_invalid_configuration_is_400():
    org = make_org()
    owner = make_owner(org, "owner@example.com")
    agent = _make_agent(org)

    response = acting_as(signed_in_client(owner.user), org).post(
        agent_url(agent.public_id, "versions/"),
        {"configuration": {"instructions": "No schema version."}},
        format="json",
    )

    assert response.status_code == 400
    assert response.json()["code"] == "validation_error"


@pytest.mark.django_db
def test_create_version_with_a_secret_like_key_is_400_and_stores_nothing():
    org = make_org()
    owner = make_owner(org, "owner@example.com")
    agent = _make_agent(org)
    bad = dict(VALID_CONFIGURATION, behaviour={"api_key": "sk-live-123"})

    response = acting_as(signed_in_client(owner.user), org).post(
        agent_url(agent.public_id, "versions/"), {"configuration": bad}, format="json"
    )

    assert response.status_code == 400
    assert not apps.get_model("agents", "AgentVersion").objects.filter(agent=agent).exists()


@pytest.mark.django_db
def test_list_versions_requires_agents_view_and_is_scoped_to_the_agent():
    org = make_org()
    viewer = make_member(org, "viewer@example.com")
    grant_permission(org, viewer, "agents.view")
    agent = _make_agent(org)
    other_agent = _make_agent(org, name="Other Agent")
    owner = make_owner(org, "owner@example.com")
    acting_as(signed_in_client(owner.user), org).post(
        agent_url(other_agent.public_id, "versions/"),
        {"configuration": VALID_CONFIGURATION},
        format="json",
    )

    response = acting_as(signed_in_client(viewer.user), org).get(
        agent_url(agent.public_id, "versions/")
    )

    assert response.status_code == 200
    assert response.json()["results"] == []


# --- publish ------------------------------------------------------------------------


@pytest.mark.django_db
def test_publish_version_activates_the_agent():
    org = make_org()
    owner = make_owner(org, "owner@example.com")
    grant_permission(org, owner, "agents.publish")
    agent = _make_agent(org)

    _publish_one_version(org, owner.user, agent)

    agent.refresh_from_db()
    assert agent.status == "published"
    assert agent.active_version is not None


@pytest.mark.django_db
def test_publish_requires_agents_publish():
    org = make_org()
    owner = make_owner(org, "owner@example.com")
    editor = make_member(org, "editor@example.com")
    grant_permission(org, editor, "agents.configure")
    agent = _make_agent(org)
    version_id = (
        acting_as(signed_in_client(owner.user), org)
        .post(
            agent_url(agent.public_id, "versions/"),
            {"configuration": VALID_CONFIGURATION},
            format="json",
        )
        .json()["version_id"]
    )

    response = acting_as(signed_in_client(editor.user), org).post(
        agent_url(agent.public_id, f"versions/{version_id}/publish/")
    )

    assert response.status_code == 403
    agent.refresh_from_db()
    assert agent.status == "draft"


@pytest.mark.django_db
def test_publish_a_version_of_another_agent_is_404():
    org = make_org()
    owner = make_owner(org, "owner@example.com")
    grant_permission(org, owner, "agents.publish")
    agent = _make_agent(org, name="First")
    other_agent = _make_agent(org, name="Second")
    version_id = (
        acting_as(signed_in_client(owner.user), org)
        .post(
            agent_url(other_agent.public_id, "versions/"),
            {"configuration": VALID_CONFIGURATION},
            format="json",
        )
        .json()["version_id"]
    )

    response = acting_as(signed_in_client(owner.user), org).post(
        agent_url(agent.public_id, f"versions/{version_id}/publish/")
    )

    assert response.status_code == 404


# --- pause, resume, archive ---------------------------------------------------------


@pytest.mark.django_db
def test_pause_a_published_agent_then_resume_it():
    org = make_org()
    owner = make_owner(org, "owner@example.com")
    grant_permission(org, owner, "agents.publish")
    grant_permission(org, owner, "agents.pause")
    agent = _make_agent(org)
    _publish_one_version(org, owner.user, agent)
    client = acting_as(signed_in_client(owner.user), org)

    paused = client.post(agent_url(agent.public_id, "pause/"))
    resumed = client.post(agent_url(agent.public_id, "resume/"))

    assert paused.status_code == 200
    assert resumed.status_code == 200
    agent.refresh_from_db()
    assert agent.status == "published"


@pytest.mark.django_db
def test_pause_a_draft_agent_is_an_invalid_transition_400():
    org = make_org()
    owner = make_owner(org, "owner@example.com")
    grant_permission(org, owner, "agents.pause")
    agent = _make_agent(org)

    response = acting_as(signed_in_client(owner.user), org).post(
        agent_url(agent.public_id, "pause/")
    )

    assert response.status_code == 400
    assert response.json()["code"] == "validation_error"


@pytest.mark.django_db
def test_pause_requires_agents_pause():
    org = make_org()
    viewer = make_member(org, "viewer@example.com")
    grant_permission(org, viewer, "agents.view")
    agent = _make_agent(org, status="published")

    response = acting_as(signed_in_client(viewer.user), org).post(
        agent_url(agent.public_id, "pause/")
    )

    assert response.status_code == 403


@pytest.mark.django_db
def test_archive_an_agent_then_archiving_again_is_400():
    org = make_org()
    owner = make_owner(org, "owner@example.com")
    grant_permission(org, owner, "agents.configure")
    agent = _make_agent(org)
    client = acting_as(signed_in_client(owner.user), org)

    first = client.post(agent_url(agent.public_id, "archive/"))
    second = client.post(agent_url(agent.public_id, "archive/"))

    assert first.status_code == 200
    assert second.status_code == 400
    agent.refresh_from_db()
    assert agent.status == "archived"
