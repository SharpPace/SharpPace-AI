"""Coverage tests for agents/management_services.py (Task 5.05).

Covers the database-race branch of create_agent and the guard branches of update_agent.
The race is simulated by making the ORM create raise IntegrityError, because the unique
constraint is already enforced by the explicit pre-check in the service.
"""

from unittest import mock

import pytest
from django.db import IntegrityError

from agents.management_services import create_agent, update_agent
from agents.models import Agent
from core.exceptions import DomainConflictError, DomainValidationError
from core.tests.api_test_helpers import make_org, make_owner


def _agent(org, name="Order Helper", status="draft"):
    return Agent.objects.create(organisation=org, name=name, status=status)


@pytest.mark.django_db
def test_create_agent_maps_a_database_race_on_the_name_to_a_conflict():
    org = make_org()
    owner = make_owner(org, "owner@example.com")

    with mock.patch.object(Agent.objects, "create", side_effect=IntegrityError):
        with pytest.raises(DomainConflictError) as excinfo:
            create_agent(
                organisation=org,
                name="Race",
                actor=owner.user,
                actor_membership=owner,
            )

    assert excinfo.value.code == "conflict"


@pytest.mark.django_db
def test_update_agent_refuses_an_archived_agent():
    org = make_org()
    owner = make_owner(org, "owner@example.com")
    agent = _agent(org, status="archived")

    with pytest.raises(DomainValidationError):
        update_agent(agent, actor=owner.user, actor_membership=owner, name="Renamed")

    agent.refresh_from_db()
    assert agent.name == "Order Helper"


@pytest.mark.django_db
def test_update_agent_refuses_a_name_already_used_by_another_agent():
    org = make_org()
    owner = make_owner(org, "owner@example.com")
    _agent(org, name="Taken")
    agent = _agent(org, name="Mine")

    with pytest.raises(DomainConflictError):
        update_agent(agent, actor=owner.user, actor_membership=owner, name="Taken")

    agent.refresh_from_db()
    assert agent.name == "Mine"


@pytest.mark.django_db
def test_update_agent_changes_only_the_fields_given():
    org = make_org()
    owner = make_owner(org, "owner@example.com")
    agent = _agent(org)

    update_agent(agent, actor=owner.user, actor_membership=owner, description="Answers orders.")

    agent.refresh_from_db()
    assert agent.description == "Answers orders."
    assert agent.name == "Order Helper"
    assert agent.updated_by_id == owner.user_id


@pytest.mark.django_db
def test_update_agent_renames_to_a_free_name():
    org = make_org()
    owner = make_owner(org, "owner@example.com")
    agent = _agent(org)

    update_agent(agent, actor=owner.user, actor_membership=owner, name="Shipping Helper")

    agent.refresh_from_db()
    assert agent.name == "Shipping Helper"
