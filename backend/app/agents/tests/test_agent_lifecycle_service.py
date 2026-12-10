"""Task 4.03 — agent lifecycle service tests (RED where marked).

Tests the state machine in the approved consolidated Phase 4 proposal §6
(docs/engineering/proposals/phase-04-consolidated-proposal.md), against
`agents/services.py`.

Rules encoded:
- Publishing a version never un-pauses an agent; activation and rollback never
  change a paused agent's status (§6 rules 2 and 3).
- Published and archived versions keep their configuration and published_at; rollback
  does not rewrite either (§6 rules 4 and 6).
- Archived is terminal in Phase 4: no lifecycle call may move an archived agent (§6 rule 7, OD-2).
- A draft may exist alongside an active version (§6 rule 9).
- Every transition writes exactly one DomainAuditEvent with snapshot ids and a
  redacted payload (§6 rule 12, §8).
- Lifecycle calls lock the agent row. The concurrency case uses transaction=True so the
  row lock is real and not hidden by an outer test transaction (§6 rule 11).
- No hard-delete entry point exists (§6 rule 8).

Expected RED on the incorporated services.py:
- test_create_draft_version_rejects_invalid_configuration: create_draft_version does not
  call validate_agent_configuration yet (proposal §7 says it should).
- test_archiving_an_archived_agent_is_rejected: archive() has no guard for an agent that
  is already archived.
Everything else is expected to pass against the incorporated code, and the report will say so.

Cross-app audit rows are read through the registry (apps.get_model), never imported,
so this domain app does not import another domain app's models.
"""

import threading

import pytest
from django.apps import apps
from django.db import connection, transaction

from agents import services
from agents.models import Agent, AgentVersion
from core.exceptions import DomainValidationError

VALID_CONFIG = {"schema_version": 1, "instructions": "Answer order questions.", "response": {}}


def _org(name="Acme Retail", slug="acme-retail"):
    organisation_model = apps.get_model("organisations", "Organisation")
    return organisation_model.objects.create(name=name, slug=slug)


def _agent(organisation, name="Support Bot"):
    return Agent.objects.create(organisation=organisation, name=name)


def _new_published_version(agent, configuration=None):
    draft = services.create_draft_version(agent, configuration=configuration or dict(VALID_CONFIG))
    services.publish_version(agent, draft)
    draft.refresh_from_db()
    return draft


def _audit_events():
    return apps.get_model("audit", "DomainAuditEvent").objects.all()


# --- Draft creation ---------------------------------------------------------


@pytest.mark.django_db
def test_first_draft_is_version_one_in_draft_status():
    agent = _agent(_org())
    draft = services.create_draft_version(agent, configuration=dict(VALID_CONFIG))
    assert draft.version_number == 1
    assert draft.publication_status == AgentVersion.PublicationStatus.DRAFT


@pytest.mark.django_db
def test_next_draft_is_max_version_plus_one():
    agent = _agent(_org())
    services.create_draft_version(agent, configuration=dict(VALID_CONFIG))
    second = services.create_draft_version(agent, configuration=dict(VALID_CONFIG))
    assert second.version_number == 2


@pytest.mark.django_db
def test_draft_clones_source_configuration_without_sharing_the_object():
    agent = _agent(_org())
    source = _new_published_version(agent)
    clone = services.create_draft_version(agent, source_version=source)
    clone.configuration["instructions"] = "changed in the draft"
    clone.save()
    source.refresh_from_db()
    assert source.configuration["instructions"] == "Answer order questions."


@pytest.mark.django_db
def test_draft_from_another_agents_version_is_rejected():
    org = _org()
    first = _agent(org, name="A")
    second = _agent(org, name="B")
    foreign_version = _new_published_version(first)
    with pytest.raises(DomainValidationError):
        services.create_draft_version(second, source_version=foreign_version)


@pytest.mark.django_db
def test_draft_is_allowed_while_another_version_is_active():
    agent = _agent(_org())
    _new_published_version(agent)
    draft = services.create_draft_version(agent, configuration=dict(VALID_CONFIG))
    agent.refresh_from_db()
    assert agent.active_version_id is not None
    assert draft.publication_status == AgentVersion.PublicationStatus.DRAFT


@pytest.mark.django_db
def test_draft_on_archived_agent_is_rejected():
    agent = _agent(_org())
    services.archive(agent)
    with pytest.raises(DomainValidationError):
        services.create_draft_version(agent, configuration=dict(VALID_CONFIG))


@pytest.mark.django_db
def test_create_draft_version_rejects_invalid_configuration():
    """RED: create_draft_version does not call validate_agent_configuration yet (§7)."""
    agent = _agent(_org())
    with pytest.raises(DomainValidationError):
        services.create_draft_version(agent, configuration={"unexpected_key": True})


# --- Publication ------------------------------------------------------------


@pytest.mark.django_db
def test_publish_moves_draft_to_published_and_activates_it():
    agent = _agent(_org())
    draft = services.create_draft_version(agent, configuration=dict(VALID_CONFIG))
    services.publish_version(agent, draft)
    agent.refresh_from_db()
    draft.refresh_from_db()
    assert draft.publication_status == AgentVersion.PublicationStatus.PUBLISHED
    assert agent.active_version_id == draft.id
    assert agent.config_version == draft.version_number
    assert agent.status == Agent.Status.PUBLISHED


@pytest.mark.django_db
def test_publish_stamps_published_at():
    agent = _agent(_org())
    version = _new_published_version(agent)
    assert version.published_at is not None


@pytest.mark.django_db
def test_publish_keeps_a_paused_agent_paused():
    agent = _agent(_org())
    _new_published_version(agent)
    services.pause(agent)
    next_draft = services.create_draft_version(agent, configuration=dict(VALID_CONFIG))
    services.publish_version(agent, next_draft)
    agent.refresh_from_db()
    assert agent.status == Agent.Status.PAUSED
    assert agent.active_version_id == next_draft.id


@pytest.mark.django_db
def test_publish_rejects_a_version_that_is_not_a_draft():
    agent = _agent(_org())
    published = _new_published_version(agent)
    with pytest.raises(DomainValidationError):
        services.publish_version(agent, published)


@pytest.mark.django_db
def test_publish_rejects_a_version_of_another_agent():
    org = _org()
    first = _agent(org, name="A")
    second = _agent(org, name="B")
    draft_of_first = services.create_draft_version(first, configuration=dict(VALID_CONFIG))
    with pytest.raises(DomainValidationError):
        services.publish_version(second, draft_of_first)


@pytest.mark.django_db
def test_publish_on_archived_agent_is_rejected():
    agent = _agent(_org())
    draft = services.create_draft_version(agent, configuration=dict(VALID_CONFIG))
    services.archive(agent)
    with pytest.raises(DomainValidationError):
        services.publish_version(agent, draft)


# --- Activation -------------------------------------------------------------


@pytest.mark.django_db
def test_activate_published_version_sets_active_and_config_version():
    agent = _agent(_org())
    first = _new_published_version(agent)
    _new_published_version(agent)
    services.activate_version(agent, first)
    agent.refresh_from_db()
    assert agent.active_version_id == first.id
    assert agent.config_version == first.version_number


@pytest.mark.django_db
def test_activate_rejects_a_draft_version():
    agent = _agent(_org())
    _new_published_version(agent)
    draft = services.create_draft_version(agent, configuration=dict(VALID_CONFIG))
    with pytest.raises(DomainValidationError):
        services.activate_version(agent, draft)


@pytest.mark.django_db
def test_activate_rejects_an_archived_version():
    agent = _agent(_org())
    first = _new_published_version(agent)
    _new_published_version(agent)
    first.publication_status = AgentVersion.PublicationStatus.ARCHIVED
    first.save()
    with pytest.raises(DomainValidationError):
        services.activate_version(agent, first)


@pytest.mark.django_db
def test_activate_keeps_a_paused_agent_paused():
    agent = _agent(_org())
    first = _new_published_version(agent)
    second = _new_published_version(agent)
    services.pause(agent)
    services.activate_version(agent, first)
    agent.refresh_from_db()
    assert agent.status == Agent.Status.PAUSED
    assert agent.active_version_id == first.id
    assert second.publication_status == AgentVersion.PublicationStatus.PUBLISHED


@pytest.mark.django_db
def test_activate_does_not_change_published_at():
    agent = _agent(_org())
    first = _new_published_version(agent)
    original_published_at = first.published_at
    _new_published_version(agent)
    services.activate_version(agent, first)
    first.refresh_from_db()
    assert first.published_at == original_published_at


# --- Rollback ---------------------------------------------------------------


@pytest.mark.django_db
def test_rollback_to_an_earlier_published_version_succeeds():
    agent = _agent(_org())
    first = _new_published_version(agent)
    _new_published_version(agent)
    services.rollback(agent, first)
    agent.refresh_from_db()
    assert agent.active_version_id == first.id
    assert agent.status == Agent.Status.PUBLISHED


@pytest.mark.django_db
def test_rollback_to_the_current_active_version_is_rejected():
    agent = _agent(_org())
    _new_published_version(agent)
    current = _new_published_version(agent)
    with pytest.raises(DomainValidationError):
        services.rollback(agent, current)


@pytest.mark.django_db
def test_rollback_to_a_later_version_is_rejected():
    agent = _agent(_org())
    first = _new_published_version(agent)
    later = _new_published_version(agent)
    services.activate_version(agent, first)
    with pytest.raises(DomainValidationError):
        services.rollback(agent, later)


@pytest.mark.django_db
def test_rollback_to_a_draft_or_archived_version_is_rejected():
    agent = _agent(_org())
    first = _new_published_version(agent)
    _new_published_version(agent)
    draft = services.create_draft_version(agent, configuration=dict(VALID_CONFIG))
    with pytest.raises(DomainValidationError):
        services.rollback(agent, draft)
    first.publication_status = AgentVersion.PublicationStatus.ARCHIVED
    first.save()
    with pytest.raises(DomainValidationError):
        services.rollback(agent, first)


@pytest.mark.django_db
def test_rollback_does_not_change_target_configuration_or_published_at():
    agent = _agent(_org())
    first = _new_published_version(agent)
    _new_published_version(agent)
    before = (first.configuration, first.published_at)
    services.rollback(agent, first)
    first.refresh_from_db()
    assert (first.configuration, first.published_at) == before


@pytest.mark.django_db
def test_rollback_keeps_a_paused_agent_paused():
    agent = _agent(_org())
    first = _new_published_version(agent)
    _new_published_version(agent)
    services.pause(agent)
    services.rollback(agent, first)
    agent.refresh_from_db()
    assert agent.status == Agent.Status.PAUSED
    assert agent.active_version_id == first.id


# --- Pause and resume -------------------------------------------------------


@pytest.mark.django_db
def test_pause_is_only_allowed_from_published():
    agent = _agent(_org())
    with pytest.raises(DomainValidationError):
        services.pause(agent)
    _new_published_version(agent)
    services.pause(agent)
    with pytest.raises(DomainValidationError):
        services.pause(agent)


@pytest.mark.django_db
def test_resume_is_only_allowed_from_paused_and_restores_published():
    agent = _agent(_org())
    _new_published_version(agent)
    with pytest.raises(DomainValidationError):
        services.resume(agent)
    services.pause(agent)
    services.resume(agent)
    agent.refresh_from_db()
    assert agent.status == Agent.Status.PUBLISHED


# --- Archival ---------------------------------------------------------------


@pytest.mark.django_db
def test_archive_preserves_the_active_version_as_history():
    agent = _agent(_org())
    version = _new_published_version(agent)
    services.archive(agent)
    agent.refresh_from_db()
    assert agent.status == Agent.Status.ARCHIVED
    assert agent.active_version_id == version.id


@pytest.mark.django_db
@pytest.mark.parametrize(
    "call",
    [
        lambda agent, version: services.publish_version(agent, version),
        lambda agent, version: services.activate_version(agent, version),
        lambda agent, version: services.rollback(agent, version),
        lambda agent, version: services.pause(agent),
        lambda agent, version: services.resume(agent),
        lambda agent, version: services.create_draft_version(
            agent, configuration=dict(VALID_CONFIG)
        ),
    ],
    ids=["publish", "activate", "rollback", "pause", "resume", "create_draft"],
)
def test_archived_agent_rejects_every_other_lifecycle_call(call):
    agent = _agent(_org())
    version = _new_published_version(agent)
    services.archive(agent)
    with pytest.raises(DomainValidationError):
        call(agent, version)


@pytest.mark.django_db
def test_archiving_an_archived_agent_is_rejected():
    """RED: archive() has no guard against an agent that is already archived."""
    agent = _agent(_org())
    services.archive(agent)
    with pytest.raises(DomainValidationError):
        services.archive(agent)


# --- Audit ------------------------------------------------------------------


@pytest.mark.django_db
def test_publish_writes_one_domain_audit_event_with_snapshot_ids():
    org = _org()
    agent = _agent(org)
    draft = services.create_draft_version(agent, configuration=dict(VALID_CONFIG))
    before = _audit_events().count()
    services.publish_version(agent, draft)
    events = _audit_events()
    assert events.count() == before + 1
    event = events.latest("occurred_at")
    assert event.event_type == "agent.version.published"
    assert event.entity_type == "agent"
    assert event.entity_ref == str(agent.public_id)
    assert event.organisation_id == org.id


@pytest.mark.django_db
def test_pause_writes_an_audit_event():
    agent = _agent(_org())
    _new_published_version(agent)
    before = _audit_events().count()
    services.pause(agent)
    assert _audit_events().count() == before + 1
    assert _audit_events().latest("occurred_at").event_type == "agent.paused"


@pytest.mark.django_db
def test_audit_payload_contains_only_status_and_config_version():
    agent = _agent(_org())
    _new_published_version(agent)
    services.pause(agent)
    payload = _audit_events().latest("occurred_at").redacted_payload
    assert set(payload) == {"status", "config_version"}


# --- Structure --------------------------------------------------------------


@pytest.mark.unit
def test_no_hard_delete_entry_point_is_exposed():
    names = [name for name in dir(services) if not name.startswith("_")]
    assert not [name for name in names if "delete" in name.lower()]


# --- Concurrency (real row lock, not wrapped by an outer test transaction) --


@pytest.mark.django_db(transaction=True)
def test_lifecycle_call_waits_for_a_row_lock_held_by_another_transaction():
    agent = _agent(_org())
    _new_published_version(agent)
    lock_taken = threading.Event()
    release_lock = threading.Event()
    outcome = {}

    def hold_row_lock():
        try:
            with transaction.atomic():
                Agent.objects.select_for_update().get(pk=agent.pk)
                lock_taken.set()
                release_lock.wait(timeout=10)
        finally:
            connection.close()

    def run_pause():
        try:
            services.pause(agent)
            outcome["ok"] = True
        except Exception as exc:
            outcome["error"] = exc
        finally:
            connection.close()

    holder = threading.Thread(target=hold_row_lock)
    waiter = threading.Thread(target=run_pause)
    holder.start()
    assert lock_taken.wait(timeout=10)
    waiter.start()
    waiter.join(timeout=1)
    assert waiter.is_alive(), "pause() ran while another transaction held the agent row lock"
    release_lock.set()
    waiter.join(timeout=10)
    holder.join(timeout=10)
    assert outcome.get("error") is None
    assert outcome.get("ok") is True
    agent.refresh_from_db()
    assert agent.status == Agent.Status.PAUSED
