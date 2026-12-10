"""Task 4.15 — Phase 4 model relationship verification (consolidated proposal §5, §12).

Verifies, against the real PostgreSQL schema, the two cross-model tenant-owned
relationships that Phase 4 introduces, plus the app-structure guard. The database
checks use `bulk_create`, `QuerySet.update` and raw SQL, because those bypass the
model's own `save()` checks. A passing test therefore proves the database constraint
exists and works, not just the application code.

Relationships (proposal §5):
1. agents_agent(organisation_id, id) <- agents_agentversion(organisation_id, agent_id)
   composite FK, ON DELETE CASCADE. Migration 0002 (present).
2. agents_agentversion(organisation_id, agent_id, id) <- agents_agent(organisation_id, id, active_version_id)
   composite FK, ON DELETE SET NULL (active_version_id). Migration 0003 (NOT YET CREATED).

Expected RED on the current repository: every test that depends on relationship 2
(the pg_constraint check, the two cross-tenant/cross-agent update refusals and the
pointer-nulling test). Their failures are caused by the missing migration 0003, not by a
test error. Everything else is expected to pass.

Scope limit: the database check needs PostgreSQL 15+ (for the SET NULL (column) form).
The version test below reports the server version rather than assuming it.
"""

import ast
from pathlib import Path

import pytest
from django.apps import apps
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import IntegrityError, connection, transaction

from agents import services
from agents.models import Agent, AgentVersion

AGENTS_DIR = Path(__file__).resolve().parents[2] / "agents"
FORBIDDEN_DOMAIN_IMPORTS = {"organisations", "permissions", "user", "accounts", "audit"}
VALID_CONFIG = {"schema_version": 1, "instructions": "Answer order questions.", "response": {}}
PG15_SERVER_VERSION_NUM = 150000
RELATIONSHIP_1_FK = "agents_agentversion_tenant_agent_fk"
RELATIONSHIP_2_FK = "agents_agent_tenant_active_version_fk"
PARENT_UNIQUE_KEYS = ("agent_org_id_key", "agent_version_org_agent_id_key")


def _org(slug):
    organisation_model = apps.get_model("organisations", "Organisation")
    return organisation_model.objects.create(name=slug.title(), slug=slug)


def _agent(organisation, name):
    return Agent.objects.create(organisation=organisation, name=name)


def _draft(agent):
    return services.create_draft_version(agent, configuration=dict(VALID_CONFIG))


def _constraint_names(table, kind):
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT conname FROM pg_constraint WHERE conrelid = %s::regclass AND contype = %s",
            [table, kind],
        )
        return {row[0] for row in cursor.fetchall()}


# --- Structure guard --------------------------------------------------------


@pytest.mark.unit
def test_agents_is_an_installed_app():
    assert "agents" in settings.INSTALLED_APPS


@pytest.mark.unit
def test_agents_app_imports_no_other_domain_app():
    offending = []
    for path in AGENTS_DIR.rglob("*.py"):
        if "tests" in path.parts or "migrations" in path.parts:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                roots = [alias.name.split(".")[0] for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                roots = [node.module.split(".")[0]]
            else:
                continue
            offending.extend(
                f"{path.name}: {root}" for root in roots if root in FORBIDDEN_DOMAIN_IMPORTS
            )
    assert offending == []


# --- Database environment and constraint existence --------------------------


@pytest.mark.django_db
def test_postgres_server_is_version_15_or_later():
    with connection.cursor() as cursor:
        cursor.execute("SHOW server_version_num")
        version_num = int(cursor.fetchone()[0])
    assert version_num >= PG15_SERVER_VERSION_NUM, version_num


@pytest.mark.django_db
def test_parent_unique_keys_exist_as_composite_fk_targets():
    names = _constraint_names("agents_agent", "u") | _constraint_names("agents_agentversion", "u")
    assert set(PARENT_UNIQUE_KEYS) <= names


@pytest.mark.django_db
def test_relationship_1_composite_fk_exists_on_agentversion():
    assert RELATIONSHIP_1_FK in _constraint_names("agents_agentversion", "f")


@pytest.mark.django_db
def test_relationship_2_composite_fk_exists_on_agent():
    """RED until migration 0003_agent_active_version is created (proposal §10.1)."""
    assert RELATIONSHIP_2_FK in _constraint_names("agents_agent", "f")


@pytest.mark.django_db
def test_relationship_1_cascades_at_the_database_level():
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT confdeltype FROM pg_constraint WHERE conname = %s", [RELATIONSHIP_1_FK]
        )
        row = cursor.fetchone()
    assert row is not None and row[0] == "c"  # 'c' = CASCADE


@pytest.mark.django_db
def test_makemigrations_check_reports_no_pending_changes():
    try:
        call_command("makemigrations", "--check", "--dry-run", verbosity=0)
    except SystemExit as exit_request:  # makemigrations --check exits non-zero on changes
        pytest.fail(f"makemigrations --check found pending changes (exit {exit_request.code})")


# --- Relationship 1: agentversion -> agent ----------------------------------


@pytest.mark.django_db
def test_bulk_create_version_with_another_orgs_agent_is_refused_by_the_database():
    org_a = _org("org-a")
    org_b = _org("org-b")
    foreign_agent = _agent(org_b, "Foreign")
    version = AgentVersion(
        organisation=org_a,
        agent=foreign_agent,
        version_number=1,
        configuration=dict(VALID_CONFIG),
        publication_status=AgentVersion.PublicationStatus.DRAFT,
    )
    with pytest.raises(IntegrityError), transaction.atomic():
        AgentVersion.objects.bulk_create([version])


@pytest.mark.django_db
def test_queryset_update_repointing_a_version_to_another_orgs_agent_is_refused_by_the_database():
    org_a = _org("org-a")
    org_b = _org("org-b")
    own_agent = _agent(org_a, "Own")
    foreign_agent = _agent(org_b, "Foreign")
    version = _draft(own_agent)
    with pytest.raises(IntegrityError), transaction.atomic():
        AgentVersion.objects.filter(pk=version.pk).update(agent=foreign_agent)


@pytest.mark.django_db
def test_deleting_an_agent_row_cascades_to_its_versions_in_the_database():
    organisation = _org("org-a")
    agent = _agent(organisation, "Doomed")
    _draft(agent)
    _draft(agent)
    with connection.cursor() as cursor:
        cursor.execute("DELETE FROM agents_agent WHERE id = %s", [agent.pk])
    assert not AgentVersion.objects.filter(agent_id=agent.pk).exists()


# --- Relationship 2: agent.active_version -> agentversion -------------------


@pytest.mark.django_db
def test_active_version_pointing_at_another_orgs_version_is_refused_by_the_database():
    """RED until migration 0003 exists."""
    org_a = _org("org-a")
    org_b = _org("org-b")
    agent_a = _agent(org_a, "A")
    foreign_version = _draft(_agent(org_b, "B"))
    with pytest.raises(IntegrityError), transaction.atomic():
        Agent.objects.filter(pk=agent_a.pk).update(active_version=foreign_version)


@pytest.mark.django_db
def test_active_version_pointing_at_another_agents_version_is_refused_by_the_database():
    """RED until migration 0003 exists."""
    organisation = _org("org-a")
    agent_a = _agent(organisation, "A")
    sibling_version = _draft(_agent(organisation, "B"))
    with pytest.raises(IntegrityError), transaction.atomic():
        Agent.objects.filter(pk=agent_a.pk).update(active_version=sibling_version)


@pytest.mark.django_db
def test_active_version_may_be_null_for_a_draft_agent():
    organisation = _org("org-a")
    agent = _agent(organisation, "Draft only")
    _draft(agent)
    Agent.objects.filter(pk=agent.pk).update(active_version=None)
    agent.refresh_from_db()
    assert agent.active_version_id is None


@pytest.mark.django_db
def test_deleting_the_active_version_nulls_only_the_pointer_in_the_database():
    """RED until migration 0003 exists: without it the pointer dangles."""
    organisation = _org("org-a")
    agent = _agent(organisation, "Pointer")
    version = _draft(agent)
    Agent.objects.filter(pk=agent.pk).update(active_version=version)
    with connection.cursor() as cursor:
        cursor.execute("DELETE FROM agents_agentversion WHERE id = %s", [version.pk])
    agent.refresh_from_db()
    assert agent.active_version_id is None
    assert agent.organisation_id == organisation.pk
    assert agent.pk is not None


@pytest.mark.django_db
def test_model_save_refuses_an_active_version_from_another_agent():
    """Defence in depth: the application check fires before the database check."""
    organisation = _org("org-a")
    agent_a = _agent(organisation, "A")
    sibling_version = _draft(_agent(organisation, "B"))
    agent_a.active_version = sibling_version
    with pytest.raises(ValidationError):
        agent_a.save()
