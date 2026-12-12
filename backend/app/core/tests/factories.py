"""Cross-app test factories (Phase 9).

Domain apps may not import each other (core/tests/test_app_structure.py), so
tests of one app that need rows from another use these, which resolve models
through the app registry. `core` is not a domain app, so importing this is allowed.
"""

import uuid

from django.apps import apps
from django.contrib.auth import get_user_model
from django.utils import timezone

PASSWORD = "Correct-Horse-9-battery"  # noqa: S105 - test fixture


def _unique(prefix):
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


def make_org(name=None, slug=None):
    name = name or _unique("Org")
    return apps.get_model("organisations", "Organisation").objects.create(
        name=name, slug=slug or name.lower()
    )


def make_agent(org, name=None):
    return apps.get_model("agents", "Agent").objects.create(
        organisation=org, name=name or _unique("Support")
    )


def make_membership(org, email=None):
    user = get_user_model().objects.create_user(
        email=email or f"{_unique('staff')}@example.com", password=PASSWORD
    )
    return apps.get_model("organisations", "OrganisationMembership").objects.create(
        organisation=org, user=user
    )


def make_customer(org, **extra):
    return apps.get_model("conversations", "CustomerRecord").objects.create(
        organisation=org, **extra
    )


def make_conversation(org, customer=None, **extra):
    return apps.get_model("conversations", "Conversation").objects.create(
        organisation=org,
        agent=extra.pop("agent", None) or make_agent(org),
        customer=customer or make_customer(org),
        **extra,
    )


def make_published_agent(org, name=None, **config):
    """A published support agent with an active, published version (Phase 9 runtime tests)."""
    agent_model = apps.get_model("agents", "Agent")
    version_model = apps.get_model("agents", "AgentVersion")
    agent = agent_model.objects.create(
        organisation=org, name=name or _unique("Support"), status="published"
    )
    configuration = {
        "schema_version": 1,
        "instructions": "Help shoppers politely.",
        "response": {"max_characters": 1500},
        "capabilities": ["knowledge.read"],
    } | config
    version = version_model.objects.create(
        organisation=org,
        agent=agent,
        version_number=1,
        configuration=configuration,
        publication_status="published",
        published_at=timezone.now(),
    )
    agent_model.objects.filter(pk=agent.pk).update(active_version=version)
    agent.refresh_from_db()
    return agent


def make_knowledge_base(org, name=None):
    return apps.get_model("knowledge", "KnowledgeBase").objects.create(
        organisation=org, name=name or _unique("KB")
    )
