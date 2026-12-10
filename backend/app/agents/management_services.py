"""Agent create and update services (Task 5.05).

Lifecycle transitions (publish, pause, resume, archive) and versions are in
agents/services.py (4.02, 4.03) and are called from the views, not reimplemented here.
"""

from django.db import IntegrityError, transaction

from agents.models import Agent
from agents.services import _audit, _lock_agent
from core.exceptions import DomainConflictError, DomainValidationError

NAME_IN_USE_MESSAGE = "An agent with that name already exists."


@transaction.atomic
def create_agent(
    *,
    organisation,
    name,
    actor,
    actor_membership,
    description="",
    agent_type=Agent.AgentType.SUPPORT,
):
    """Create a draft agent. Name is unique per tenant."""
    if Agent.objects.filter(organisation=organisation, name=name).exists():
        raise DomainConflictError(NAME_IN_USE_MESSAGE)
    try:
        with transaction.atomic():
            agent = Agent.objects.create(
                organisation=organisation,
                name=name,
                description=description,
                agent_type=agent_type,
                created_by=actor,
                updated_by=actor,
            )
    except IntegrityError:
        raise DomainConflictError(NAME_IN_USE_MESSAGE) from None
    _audit(agent, "agent.created", actor, actor_membership)
    return agent


@transaction.atomic
def update_agent(agent, *, actor, actor_membership, name=None, description=None):
    """Change name or description. Configuration goes through versions (4.02), not here."""
    agent = _lock_agent(agent)
    if agent.status == Agent.Status.ARCHIVED:
        raise DomainValidationError("An archived agent cannot be changed.")
    if name is not None:
        if (
            Agent.objects.filter(organisation_id=agent.organisation_id, name=name)
            .exclude(pk=agent.pk)
            .exists()
        ):
            raise DomainConflictError(NAME_IN_USE_MESSAGE)
        agent.name = name
    if description is not None:
        agent.description = description
    agent.updated_by = actor
    agent.save(update_fields=["name", "description", "updated_by", "updated_at"])
    _audit(agent, "agent.updated", actor, actor_membership)
    return agent
