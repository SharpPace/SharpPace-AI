"""Task 4.02 — AgentVersion model tests (RED).

Written before the 4.02 migration and composite foreign keys are finalised
(CLAUDE.md section 4, step 4). Decisions these tests encode, from the approved
consolidated Phase 4 proposal (docs/engineering/proposals/phase-04-consolidated-proposal.md):

- §4.2: AgentVersion inherits TenantOwnedModel; its `agent` FK is guarded at the
  DATABASE level by a composite foreign key (OB-2), not only by clean()/save().
- §6 rule 1 and §7: a published or archived version is immutable; only
  publication_status may move forward (draft -> published -> archived).
  Archived versions cannot be unarchived.
- §12: the model matrix, the tenant-integrity cases, and the bulk/raw write
  cases. A residual gap (QuerySet.update on a published version) is marked as an
  xfail that flips to a real pass once the DB trigger lands (§14 risk 1).

Expected RED results on the incorporated code (before the 4.02 migration):
- DB-level composite-FK tests fail: no composite FK exists yet, so bulk_create and
  queryset update that cross organisations are accepted.
- test_published_version_cannot_return_to_draft fails: the incorporated check
  does not block published -> draft.
- Every other test passes against the incorporated model, and says so in the report.

The `agents` app is a domain app and must not import another domain app's models.
Organisations are created through the app registry (apps.get_model).
"""

import uuid
from datetime import timedelta

import pytest
from django.apps import apps
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import DatabaseError, IntegrityError, transaction
from django.db.models import CheckConstraint, UniqueConstraint
from django.utils import timezone

from agents.models import Agent, AgentVersion
from core.models import BaseModel
from core.tenancy import TenantManager, TenantOwnedModel

PASSWORD = "Correct-Horse-9-battery"  # noqa: S105 - test fixture


def _make_user(email="author@example.com"):
    return get_user_model().objects.create_user(email=email, password=PASSWORD)


def _make_org(name="Acme Retail", slug="acme-retail"):
    organisation_model = apps.get_model("organisations", "Organisation")
    return organisation_model.objects.create(name=name, slug=slug)


def _make_agent(organisation, name="Support Bot"):
    return Agent.objects.create(organisation=organisation, name=name)


def _make_published_version(agent, version_number=1, configuration=None):
    return AgentVersion.objects.create(
        organisation=agent.organisation,
        agent=agent,
        version_number=version_number,
        configuration=configuration or {"schema_version": 1},
        publication_status=AgentVersion.PublicationStatus.PUBLISHED,
        published_at=timezone.now(),
    )


# --- Model configuration (unit, no database) -------------------------------


@pytest.mark.unit
def test_model_lives_in_agents_app():
    assert AgentVersion._meta.app_label == "agents"


@pytest.mark.unit
def test_inherits_tenant_owned_base_for_organisation_scope():
    assert issubclass(AgentVersion, TenantOwnedModel)
    assert issubclass(AgentVersion, BaseModel)
    assert isinstance(AgentVersion._default_manager, TenantManager)


@pytest.mark.unit
def test_organisation_fk_cascades_from_tenant_base():
    organisation = AgentVersion._meta.get_field("organisation")
    assert organisation.remote_field.on_delete.__name__ == "CASCADE"


@pytest.mark.unit
def test_publication_status_choices_and_default():
    status = AgentVersion._meta.get_field("publication_status")
    assert {value for value, _label in status.choices} == {"draft", "published", "archived"}
    assert status.default == "draft"


@pytest.mark.unit
def test_version_number_is_required_positive_integer():
    version_number = AgentVersion._meta.get_field("version_number")
    assert version_number.get_internal_type() == "PositiveIntegerField"
    assert version_number.has_default() is False


@pytest.mark.unit
def test_configuration_is_json_defaulting_to_empty_object():
    configuration = AgentVersion._meta.get_field("configuration")
    assert configuration.get_internal_type() == "JSONField"
    assert configuration.get_default() == {}


@pytest.mark.unit
def test_published_at_is_optional_timestamp():
    published_at = AgentVersion._meta.get_field("published_at")
    assert published_at.null is True
    assert published_at.blank is True


@pytest.mark.unit
def test_created_by_is_nullable_set_null_provenance():
    created_by = AgentVersion._meta.get_field("created_by")
    assert created_by.null is True
    assert created_by.remote_field.on_delete.__name__ == "SET_NULL"


@pytest.mark.unit
def test_version_number_unique_per_agent_constraint_declared():
    assert any(
        isinstance(c, UniqueConstraint)
        and c.name == "agent_version_number_unique"
        and set(c.fields) == {"organisation", "agent", "version_number"}
        for c in AgentVersion._meta.constraints
    )


@pytest.mark.unit
def test_status_and_version_number_check_constraints_declared():
    names = {c.name for c in AgentVersion._meta.constraints if isinstance(c, CheckConstraint)}
    assert {"agent_version_status_valid", "agent_version_number_gte_1"} <= names


# --- Behaviour (database) --------------------------------------------------


@pytest.mark.django_db
def test_create_sets_defaults():
    agent = _make_agent(_make_org())
    version = AgentVersion.objects.create(
        organisation=agent.organisation, agent=agent, version_number=1
    )
    assert version.publication_status == "draft"
    assert version.configuration == {}
    assert version.published_at is None
    assert version.created_by is None
    assert isinstance(version.public_id, uuid.UUID)


@pytest.mark.django_db
def test_str_names_the_agent_and_version_number():
    agent = _make_agent(_make_org())
    version = AgentVersion.objects.create(
        organisation=agent.organisation, agent=agent, version_number=3
    )
    assert str(version) == f"agent:{agent.id} v3"


@pytest.mark.django_db
def test_version_number_is_unique_within_an_agent():
    agent = _make_agent(_make_org())
    AgentVersion.objects.create(organisation=agent.organisation, agent=agent, version_number=1)
    with pytest.raises(IntegrityError), transaction.atomic():
        AgentVersion.objects.create(organisation=agent.organisation, agent=agent, version_number=1)


@pytest.mark.django_db
def test_same_version_number_allowed_for_a_different_agent_in_same_organisation():
    org = _make_org()
    first = _make_agent(org, name="Bot A")
    second = _make_agent(org, name="Bot B")
    AgentVersion.objects.create(organisation=org, agent=first, version_number=1)
    AgentVersion.objects.create(organisation=org, agent=second, version_number=1)
    assert AgentVersion.objects.filter(version_number=1).count() == 2


@pytest.mark.django_db
def test_version_number_zero_rejected_by_database_constraint():
    agent = _make_agent(_make_org())
    with pytest.raises(IntegrityError), transaction.atomic():
        AgentVersion.objects.create(organisation=agent.organisation, agent=agent, version_number=0)


@pytest.mark.django_db
def test_invalid_publication_status_rejected_by_full_clean():
    agent = _make_agent(_make_org())
    version = AgentVersion(
        organisation=agent.organisation, agent=agent, version_number=1, publication_status="bogus"
    )
    with pytest.raises(ValidationError):
        version.full_clean()


@pytest.mark.django_db
def test_invalid_publication_status_rejected_by_database_constraint():
    agent = _make_agent(_make_org())
    version = AgentVersion.objects.create(
        organisation=agent.organisation, agent=agent, version_number=1
    )
    with pytest.raises(IntegrityError), transaction.atomic():
        AgentVersion.objects.filter(pk=version.pk).update(publication_status="bogus")


@pytest.mark.django_db
def test_deleting_the_agent_cascades_to_its_versions():
    agent = _make_agent(_make_org())
    version = AgentVersion.objects.create(
        organisation=agent.organisation, agent=agent, version_number=1
    )
    agent.delete()
    assert not AgentVersion.objects.filter(pk=version.pk).exists()


@pytest.mark.django_db
def test_deleting_the_creator_sets_created_by_to_null():
    agent = _make_agent(_make_org())
    author = _make_user()
    version = AgentVersion.objects.create(
        organisation=agent.organisation, agent=agent, version_number=1, created_by=author
    )
    author.delete()
    version.refresh_from_db()
    assert version.created_by_id is None
    assert AgentVersion.objects.filter(pk=version.pk).exists()


@pytest.mark.django_db
def test_deleting_the_organisation_cascades_to_versions():
    org = _make_org()
    agent = _make_agent(org)
    version = AgentVersion.objects.create(organisation=org, agent=agent, version_number=1)
    org.delete()
    assert not AgentVersion.objects.filter(pk=version.pk).exists()


@pytest.mark.django_db
def test_for_organisation_scopes_the_queryset():
    org_a = _make_org(name="Acme", slug="acme")
    org_b = _make_org(name="Bloom", slug="bloom")
    agent_a = _make_agent(org_a, name="A")
    agent_b = _make_agent(org_b, name="B")
    mine = AgentVersion.objects.create(organisation=org_a, agent=agent_a, version_number=1)
    AgentVersion.objects.create(organisation=org_b, agent=agent_b, version_number=1)
    assert list(AgentVersion.objects.for_organisation(org_a)) == [mine]


# --- Tenant integrity -------------------------------------------------------


@pytest.mark.django_db
def test_save_rejects_an_agent_from_another_organisation():
    org_a = _make_org(name="Acme", slug="acme")
    org_b = _make_org(name="Bloom", slug="bloom")
    foreign_agent = _make_agent(org_b)
    version = AgentVersion(organisation=org_a, agent=foreign_agent, version_number=1)
    with pytest.raises(ValidationError):
        version.save()


@pytest.mark.django_db
def test_bulk_create_rejects_an_agent_from_another_organisation_at_database_level():
    """RED: bulk_create skips save(), so only the DB composite FK can stop this."""
    org_a = _make_org(name="Acme", slug="acme")
    org_b = _make_org(name="Bloom", slug="bloom")
    foreign_agent = _make_agent(org_b)
    with pytest.raises(IntegrityError), transaction.atomic():
        AgentVersion.objects.bulk_create(
            [AgentVersion(organisation=org_a, agent=foreign_agent, version_number=1)]
        )


@pytest.mark.django_db
def test_queryset_update_cannot_repoint_a_version_to_an_agent_in_another_organisation():
    """RED: QuerySet.update skips save(); the composite FK must stop a cross-tenant repoint.

    The relationship-1 FK guards the organisation only, so a repoint between sibling
    agents in the same organisation is not rejected here. Agent-identity protection
    for active_version is the 4.03 composite FK (migration 0003).
    """
    org_a = _make_org(name="Acme", slug="acme")
    org_b = _make_org(name="Bloom", slug="bloom")
    agent_a = _make_agent(org_a, name="A")
    foreign_agent = _make_agent(org_b, name="B")
    version = AgentVersion.objects.create(organisation=org_a, agent=agent_a, version_number=1)
    with pytest.raises(IntegrityError), transaction.atomic():
        AgentVersion.objects.filter(pk=version.pk).update(agent=foreign_agent)


# --- Immutability of published and archived snapshots -----------------------


@pytest.mark.django_db
def test_draft_configuration_can_still_be_edited():
    agent = _make_agent(_make_org())
    version = AgentVersion.objects.create(
        organisation=agent.organisation, agent=agent, version_number=1, configuration={"a": 1}
    )
    version.configuration = {"a": 2}
    version.save()
    version.refresh_from_db()
    assert version.configuration == {"a": 2}


@pytest.mark.django_db
def test_published_configuration_cannot_change_via_save():
    agent = _make_agent(_make_org())
    version = _make_published_version(agent, configuration={"instructions": "v1"})
    version.configuration = {"instructions": "edited"}
    with pytest.raises(ValidationError):
        version.save()


@pytest.mark.django_db
def test_published_at_cannot_change_once_published():
    agent = _make_agent(_make_org())
    version = _make_published_version(agent)
    version.published_at = version.published_at + timedelta(days=1)
    with pytest.raises(ValidationError):
        version.save()


@pytest.mark.django_db
def test_published_version_can_move_to_archived_without_other_changes():
    agent = _make_agent(_make_org())
    version = _make_published_version(agent)
    version.publication_status = AgentVersion.PublicationStatus.ARCHIVED
    version.save()
    version.refresh_from_db()
    assert version.publication_status == "archived"


@pytest.mark.django_db
def test_archived_configuration_cannot_change_via_save():
    agent = _make_agent(_make_org())
    version = _make_published_version(agent)
    version.publication_status = AgentVersion.PublicationStatus.ARCHIVED
    version.save()
    version.configuration = {"instructions": "rewritten after archive"}
    with pytest.raises(ValidationError):
        version.save()


@pytest.mark.django_db
def test_archived_version_cannot_be_unarchived():
    agent = _make_agent(_make_org())
    version = _make_published_version(agent)
    version.publication_status = AgentVersion.PublicationStatus.ARCHIVED
    version.save()
    version.publication_status = AgentVersion.PublicationStatus.PUBLISHED
    with pytest.raises(ValidationError):
        version.save()


@pytest.mark.django_db
def test_published_version_cannot_return_to_draft():
    """RED: the incorporated check does not block published -> draft.

    The proposal (§6 rule 1) allows only draft -> published -> archived.
    """
    agent = _make_agent(_make_org())
    version = _make_published_version(agent)
    version.publication_status = AgentVersion.PublicationStatus.DRAFT
    with pytest.raises(ValidationError):
        version.save()


@pytest.mark.django_db
@pytest.mark.xfail(
    strict=True,
    reason=(
        "Residual risk (proposal §14.1): QuerySet.update bypasses save(). "
        "Closes when the PostgreSQL trigger on agents_agentversion lands. "
        "Strict xfail: once the trigger exists this XPASS fails the run, "
        "so the marker must then be removed."
    ),
)
def test_queryset_update_of_published_configuration_is_rejected():
    agent = _make_agent(_make_org())
    version = _make_published_version(agent, configuration={"instructions": "v1"})
    with pytest.raises((ValidationError, DatabaseError)):
        AgentVersion.objects.filter(pk=version.pk).update(configuration={"instructions": "x"})
