"""Task 5.11 — audit API (RED).

Written before the code exists (CLAUDE.md section 4, step 4). Expected to fail until
the code in docs/engineering/proposals/phase-05-consolidated-proposal.md is
incorporated.

Encoded decisions:
- Read-only. Writes return 405.
- O-4: a domain audit event is visible only if the caller holds the view permission
  for its entity type. Entity "agent" needs agents.view.
- Output never contains a raw user id, the authorization context, or the redacted
  payload keys beyond the allowlist.
"""

import pytest
from django.apps import apps

from core.tests.api_test_helpers import (
    AUTHORIZATION_EVENTS_URL,
    DOMAIN_EVENTS_URL,
    acting_as,
    grant_permission,
    make_member,
    make_org,
    make_owner,
    signed_in_client,
)


def _authz_event(org, actor_membership=None, event_type="role.assigned", **extra):
    return apps.get_model("audit", "AuthorizationAuditEvent").objects.create(
        organisation=org,
        actor_membership=actor_membership,
        event_type=event_type,
        target_type="membership",
        target_ref="target-ref",
        context={"role_key": "secret-internal-key"},
        **extra,
    )


def _domain_event(org, entity_type="agent", event_type="agent.published", actor_user_id=None):
    return apps.get_model("audit", "DomainAuditEvent").objects.create(
        organisation_id=org.id,
        event_type=event_type,
        entity_type=entity_type,
        entity_ref="entity-ref",
        actor_user_id=actor_user_id,
        redacted_payload={"status": "published"},
    )


# --- authorization events -----------------------------------------------------------


@pytest.mark.django_db
def test_authorization_events_require_audit_view():
    org = make_org()
    plain = make_member(org, "plain@example.com")

    response = acting_as(signed_in_client(plain.user), org).get(AUTHORIZATION_EVENTS_URL)

    assert response.status_code == 403


@pytest.mark.django_db
def test_authorization_events_show_only_the_active_tenant():
    org = make_org(name="Own", slug="own-co")
    other = make_org(name="Other", slug="other-co")
    auditor = make_member(org, "auditor@example.com")
    grant_permission(org, auditor, "audit.view")
    _authz_event(org, event_type="own.event")
    _authz_event(other, event_type="foreign.event")

    response = acting_as(signed_in_client(auditor.user), org).get(AUTHORIZATION_EVENTS_URL)

    assert response.status_code == 200
    types = {row["event_type"] for row in response.json()["results"]}
    assert types == {"own.event"}


@pytest.mark.django_db
def test_authorization_events_never_expose_context_or_internal_ids():
    org = make_org()
    auditor = make_member(org, "auditor@example.com")
    grant_permission(org, auditor, "audit.view")
    _authz_event(org)

    response = acting_as(signed_in_client(auditor.user), org).get(AUTHORIZATION_EVENTS_URL)

    row = response.json()["results"][0]
    assert "context" not in row
    assert "secret-internal-key" not in response.content.decode()
    assert "actor_user_id" not in row
    assert "id" not in row


@pytest.mark.django_db
def test_authorization_events_are_read_only():
    org = make_org()
    auditor = make_member(org, "auditor@example.com")
    grant_permission(org, auditor, "audit.view")

    response = acting_as(signed_in_client(auditor.user), org).post(
        AUTHORIZATION_EVENTS_URL, {"event_type": "forged"}, format="json"
    )

    assert response.status_code == 405


# --- domain events ------------------------------------------------------------------


@pytest.mark.django_db
def test_domain_events_require_audit_view():
    org = make_org()
    plain = make_member(org, "plain@example.com")

    response = acting_as(signed_in_client(plain.user), org).get(DOMAIN_EVENTS_URL)

    assert response.status_code == 403


@pytest.mark.django_db
def test_domain_event_is_hidden_without_the_entity_view_permission():
    org = make_org()
    auditor = make_member(org, "auditor@example.com")
    grant_permission(org, auditor, "audit.view")
    _domain_event(org, entity_type="agent")

    response = acting_as(signed_in_client(auditor.user), org).get(DOMAIN_EVENTS_URL)

    assert response.status_code == 200
    assert response.json()["results"] == []


@pytest.mark.django_db
def test_domain_event_is_visible_with_the_entity_view_permission():
    org = make_org()
    auditor = make_member(org, "auditor@example.com")
    grant_permission(org, auditor, "audit.view")
    grant_permission(org, auditor, "agents.view")
    _domain_event(org, entity_type="agent", event_type="agent.published")

    response = acting_as(signed_in_client(auditor.user), org).get(DOMAIN_EVENTS_URL)

    types = {row["event_type"] for row in response.json()["results"]}
    assert types == {"agent.published"}


@pytest.mark.django_db
def test_domain_events_exclude_other_tenants():
    org = make_org(name="Own", slug="own-co")
    other = make_org(name="Other", slug="other-co")
    auditor = make_member(org, "auditor@example.com")
    grant_permission(org, auditor, "audit.view")
    grant_permission(org, auditor, "agents.view")
    _domain_event(other, event_type="foreign.event")

    response = acting_as(signed_in_client(auditor.user), org).get(DOMAIN_EVENTS_URL)

    assert response.status_code == 200
    assert "foreign.event" not in response.content.decode()


@pytest.mark.django_db
def test_domain_events_never_expose_the_raw_actor_user_id():
    org = make_org()
    owner = make_owner(org, "owner@example.com")
    grant_permission(org, owner, "agents.view")
    _domain_event(org, actor_user_id=owner.user_id)

    response = acting_as(signed_in_client(owner.user), org).get(DOMAIN_EVENTS_URL)

    row = response.json()["results"][0]
    assert "actor_user_id" not in row
    assert str(owner.user_id) not in response.content.decode()


@pytest.mark.django_db
def test_domain_events_are_read_only():
    org = make_org()
    auditor = make_member(org, "auditor@example.com")
    grant_permission(org, auditor, "audit.view")

    response = acting_as(signed_in_client(auditor.user), org).delete(DOMAIN_EVENTS_URL)

    assert response.status_code == 405
