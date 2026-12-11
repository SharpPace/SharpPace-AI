"""Shared fixtures for conversations tests.

Organisations, agents, users and memberships come through the app registry,
never an import from another domain app (core/tests/test_app_structure.py
forbids domain apps importing each other's models, tests included).
"""

import uuid

from django.apps import apps
from django.contrib.auth import get_user_model

from conversations.models import Conversation, CustomerRecord

PASSWORD = "Correct-Horse-9-battery"  # noqa: S105 - test fixture


def make_org(name="Acme Retail", slug="acme-retail"):
    return apps.get_model("organisations", "Organisation").objects.create(name=name, slug=slug)


def make_agent(org, name=None):
    name = name or f"Support {uuid.uuid4().hex[:8]}"
    return apps.get_model("agents", "Agent").objects.create(organisation=org, name=name)


def make_membership(org, email="staff@example.com"):
    user = get_user_model().objects.create_user(email=email, password=PASSWORD)
    return apps.get_model("organisations", "OrganisationMembership").objects.create(
        organisation=org, user=user
    )


def make_customer(org):
    return CustomerRecord.objects.create(organisation=org)


def make_conversation(org=None, **extra):
    org = org or make_org()
    extra.setdefault("agent", make_agent(org))
    extra.setdefault("customer", make_customer(org))
    return Conversation.objects.create(organisation=org, **extra)
