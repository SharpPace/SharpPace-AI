"""Task 4.01 — Agent model tests.

Written before the implementation (CLAUDE.md section 4, step 4). Until the
`agents` app and its `Agent` model exist and the app is added to INSTALLED_APPS,
the import below fails with ModuleNotFoundError. That is the expected red state.

The `agents` app is a domain app: it must not import another domain app's models
(core/tests/test_app_structure.py scans every .py file under a domain app, tests
included). So the Organisation used by the database cases is fetched through the
app registry (`apps.get_model`), never imported from `organisations`.

Decisions these tests encode (proposal in Markdown, awaiting project-owner
approval; the owner may change any of them, and the tests change with them):

- A1: App `agents`, model `Agent`. Maps the ERD `AGENT` entity. Created in this
  task per the approved Phase 1 app map (PHASE-01.md, Task 1.06).
- A2: Inherits `core.tenancy.TenantOwnedModel` (Task 3.09), which supplies the
  `organisation` FK (on_delete CASCADE), the `TenantManager`, and — via
  `core.models.BaseModel` — created_at/updated_at. This reuses the approved
  tenant base instead of redefining an organisation FK (CLAUDE.md section 5a).
- A3: Integer pk (BigAutoField) plus a unique, non-editable UUID `public_id`,
  mirroring `user.models.User` and `organisations.Organisation`.
- A4: `name` is required free text (max_length 255), not globally unique.
- A5: `description` is optional long text.
- A6: `agent_type` is a TextChoices field; the MVP has one type, `support`.
  Default `support`. The enum allows later agent types without a schema change.
- A7: `status` is a TextChoices field: draft, published, paused, archived.
  Default draft. A database CheckConstraint rejects any other value. The
  lifecycle transitions, version activation and rollback are Task 4.03; this
  task only defines the field and its valid values.
- A8: `config_version` is a PositiveIntegerField (default 1): an integer pointer
  to the agent's active configuration version. The foreign key to AgentVersion
  is deferred to Tasks 4.02/4.03, which own that model.
- A9: `model_config_ref` is an optional CharField holding a NON-SECRET reference
  to the LLM model configuration. It is not a secret and not a foreign key; the
  LLM provider is an open decision (CLAUDE.md section 3, roadmap 6.04). Secrets
  are never stored here.
- A10: `created_by` and `updated_by` are nullable FKs to AUTH_USER_MODEL
  (on_delete SET_NULL), recording provenance only. There is no `owner` field.
- A11: `(organisation, name)` is unique: a name is unique within a tenant, and
  two tenants may share a name.
- A12: Index on `(organisation, status)`; `Meta.ordering = ["name"]`.

Unit cases need no database. Cases marked `django_db` need the Compose
PostgreSQL service on the port in .env.

Host-side run (from the repo root):  scripts/run-backend-tests.ps1 agents/tests/test_agent_model.py
Or from backend/app/:                python -m pytest agents/tests/test_agent_model.py
"""

import uuid

import pytest
from django.apps import apps
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import CheckConstraint, UniqueConstraint

from agents.models import Agent
from core.models import BaseModel
from core.tenancy import TenantManager, TenantOwnedModel

PASSWORD = "Correct-Horse-9-battery"  # noqa: S105 - test fixture


def _make_user(email="builder@example.com"):
    return get_user_model().objects.create_user(email=email, password=PASSWORD)


def _make_org(name="Acme Retail", slug="acme-retail"):
    """Create an Organisation through the registry (no cross-domain import)."""
    organisation_model = apps.get_model("organisations", "Organisation")
    return organisation_model.objects.create(name=name, slug=slug)


# --- Model configuration (unit, no database) -------------------------------


@pytest.mark.unit
def test_model_lives_in_agents_app():
    assert Agent._meta.app_label == "agents"


@pytest.mark.unit
def test_inherits_tenant_owned_base_for_organisation_scope():
    # Reuse of the Task 3.09 tenant base, not a redefined organisation FK (A2).
    assert issubclass(Agent, TenantOwnedModel)
    assert issubclass(Agent, BaseModel)
    assert isinstance(Agent._default_manager, TenantManager)


@pytest.mark.unit
def test_organisation_fk_cascades_from_tenant_base():
    organisation = Agent._meta.get_field("organisation")
    assert organisation.remote_field.on_delete.__name__ == "CASCADE"


@pytest.mark.unit
def test_primary_key_is_integer_and_public_id_is_unique_uuid():
    assert Agent._meta.pk.get_internal_type() == "BigAutoField"
    public_id = Agent._meta.get_field("public_id")
    assert public_id.unique is True
    assert public_id.editable is False
    assert public_id.default is uuid.uuid4


@pytest.mark.unit
def test_inherits_shared_base_model_for_timestamps():
    assert Agent._meta.get_field("created_at").auto_now_add is True
    assert Agent._meta.get_field("updated_at").auto_now is True


@pytest.mark.unit
def test_name_is_required_free_text():
    name = Agent._meta.get_field("name")
    assert name.get_internal_type() == "CharField"
    assert name.max_length == 255
    assert name.blank is False
    assert name.unique is False  # unique per tenant, not globally (A11)


@pytest.mark.unit
def test_description_is_optional_long_text():
    description = Agent._meta.get_field("description")
    assert description.get_internal_type() == "TextField"
    assert description.blank is True


@pytest.mark.unit
def test_agent_type_choices_and_default():
    agent_type = Agent._meta.get_field("agent_type")
    values = {value for value, _label in agent_type.choices}
    assert values == {"support"}
    assert agent_type.default == "support"


@pytest.mark.unit
def test_status_choices_and_default():
    status = Agent._meta.get_field("status")
    values = {value for value, _label in status.choices}
    assert values == {"draft", "published", "paused", "archived"}
    assert status.default == "draft"


@pytest.mark.unit
def test_config_version_is_positive_integer_default_one():
    config_version = Agent._meta.get_field("config_version")
    assert config_version.get_internal_type() == "PositiveIntegerField"
    assert config_version.default == 1


@pytest.mark.unit
def test_model_config_ref_is_optional_non_secret_charfield():
    ref = Agent._meta.get_field("model_config_ref")
    assert ref.get_internal_type() == "CharField"
    assert ref.blank is True
    # It is a plain reference string, not a relation to a secret store (A9).
    assert ref.is_relation is False


@pytest.mark.unit
def test_created_by_and_updated_by_are_nullable_provenance_fks():
    created_by = Agent._meta.get_field("created_by")
    updated_by = Agent._meta.get_field("updated_by")
    assert created_by.null is True
    assert updated_by.null is True
    assert created_by.remote_field.on_delete.__name__ == "SET_NULL"
    assert updated_by.remote_field.on_delete.__name__ == "SET_NULL"
    # Ownership is a separate protected relationship; no owner FK here (A10).
    field_names = {f.name for f in Agent._meta.get_fields()}
    assert "owner" not in field_names


@pytest.mark.unit
def test_unique_name_per_organisation_constraint_declared():
    assert any(
        isinstance(c, UniqueConstraint)
        and c.name == "agent_name_per_org_unique"
        and set(c.fields) == {"organisation", "name"}
        for c in Agent._meta.constraints
    )


@pytest.mark.unit
def test_status_check_constraint_declared():
    assert any(
        isinstance(c, CheckConstraint) and c.name == "agent_status_valid"
        for c in Agent._meta.constraints
    )


@pytest.mark.unit
def test_org_status_index_declared():
    assert any(set(index.fields) == {"organisation", "status"} for index in Agent._meta.indexes)


# --- Behaviour (database) --------------------------------------------------


@pytest.mark.django_db
def test_create_sets_defaults():
    org = _make_org()
    agent = Agent.objects.create(organisation=org, name="Support Bot")
    assert agent.agent_type == "support"
    assert agent.status == "draft"
    assert agent.config_version == 1
    assert agent.model_config_ref == ""
    assert isinstance(agent.public_id, uuid.UUID)
    assert agent.created_at is not None
    assert agent.updated_at is not None
    assert agent.created_by is None
    assert agent.updated_by is None


@pytest.mark.django_db
def test_str_is_the_name():
    org = _make_org()
    agent = Agent.objects.create(organisation=org, name="Support Bot")
    assert str(agent) == "Support Bot"


@pytest.mark.django_db
def test_name_is_unique_within_an_organisation():
    org = _make_org()
    Agent.objects.create(organisation=org, name="Support Bot")
    with pytest.raises(IntegrityError), transaction.atomic():
        Agent.objects.create(organisation=org, name="Support Bot")


@pytest.mark.django_db
def test_same_name_allowed_in_different_organisations():
    org_a = _make_org(name="Acme", slug="acme")
    org_b = _make_org(name="Bloom", slug="bloom")
    Agent.objects.create(organisation=org_a, name="Support Bot")
    # No exception: the name is unique per tenant, not globally (A11).
    Agent.objects.create(organisation=org_b, name="Support Bot")
    assert Agent.objects.filter(name="Support Bot").count() == 2


@pytest.mark.django_db
def test_invalid_status_rejected_by_full_clean():
    org = _make_org()
    agent = Agent(organisation=org, name="Support Bot", status="bogus")
    with pytest.raises(ValidationError):
        agent.full_clean()


@pytest.mark.django_db
def test_invalid_status_rejected_by_database_constraint():
    org = _make_org()
    agent = Agent.objects.create(organisation=org, name="Support Bot")
    # .update() bypasses model validation, so this reaches the DB CheckConstraint.
    with pytest.raises(IntegrityError), transaction.atomic():
        Agent.objects.filter(pk=agent.pk).update(status="bogus")


@pytest.mark.django_db
def test_invalid_agent_type_rejected_by_full_clean():
    org = _make_org()
    agent = Agent(organisation=org, name="Support Bot", agent_type="bogus")
    with pytest.raises(ValidationError):
        agent.full_clean()


@pytest.mark.django_db
def test_blank_name_rejected_by_full_clean():
    org = _make_org()
    agent = Agent(organisation=org, name="")
    with pytest.raises(ValidationError):
        agent.full_clean()


@pytest.mark.django_db
def test_created_by_and_updated_by_set_null_when_user_deleted():
    org = _make_org()
    creator = _make_user("creator@example.com")
    editor = _make_user("editor@example.com")
    agent = Agent.objects.create(
        organisation=org, name="Support Bot", created_by=creator, updated_by=editor
    )
    assert agent.created_by_id == creator.pk
    assert agent.updated_by_id == editor.pk
    creator.delete()
    editor.delete()
    agent.refresh_from_db()
    assert agent.created_by_id is None
    assert agent.updated_by_id is None
    assert Agent.objects.filter(pk=agent.pk).exists()


@pytest.mark.django_db
def test_deleting_organisation_cascades_to_agents():
    org = _make_org()
    agent = Agent.objects.create(organisation=org, name="Support Bot")
    org.delete()
    assert not Agent.objects.filter(pk=agent.pk).exists()


@pytest.mark.django_db
def test_for_organisation_scopes_the_queryset():
    org_a = _make_org(name="Acme", slug="acme")
    org_b = _make_org(name="Bloom", slug="bloom")
    mine = Agent.objects.create(organisation=org_a, name="Mine")
    Agent.objects.create(organisation=org_b, name="Theirs")
    scoped = Agent.objects.for_organisation(org_a)
    assert list(scoped) == [mine]
