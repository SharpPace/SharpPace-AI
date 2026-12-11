"""Agent lifecycle service (Task 4.03). Locks the agent row, preserves run-state,
emits an append-only domain audit event, and never mutates published history."""

import json
from copy import deepcopy

from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from agents.models import Agent, AgentVersion
from core.audit import record_domain_event
from core.exceptions import DomainValidationError

READ_ONLY_CAPABILITIES = frozenset({"knowledge.read"})

INSTRUCTIONS_MAX_BYTES = 16 * 1024
CONFIG_MAX_BYTES = 64 * 1024
CAPABILITIES_MAX = 64
SCHEMA_VERSION = 1
REQUIRED_KEYS = ("schema_version", "instructions", "response")
OBJECT_SECTIONS = ("behaviour", "response", "knowledge", "escalation")
DEFAULTS = {"behaviour": {}, "capabilities": [], "knowledge": {}, "escalation": {}}
ALLOWED_KEYS = frozenset(REQUIRED_KEYS) | frozenset(DEFAULTS)
SECRET_KEY_MARKERS = ("secret", "token", "password", "api_key", "apikey")


def _find_secret_like_key(value, path=""):
    if isinstance(value, dict):
        for key, child in value.items():
            name = f"{path}{key}"
            if any(marker in str(key).lower() for marker in SECRET_KEY_MARKERS):
                return name
            found = _find_secret_like_key(child, f"{name}.")
            if found:
                return found
    elif isinstance(value, list):
        for index, child in enumerate(value):
            found = _find_secret_like_key(child, f"{path}{index}.")
            if found:
                return found
    return None


def validate_agent_configuration(config, organisation):
    """Validate and normalise an AgentVersion configuration (proposal §7).

    Pure: no database writes. `organisation` is reserved for the Phase 7/9
    cross-reference checks and is not read yet.
    """
    if not isinstance(config, dict):
        raise DomainValidationError("Configuration must be a JSON object.")
    if len(json.dumps(config).encode("utf-8")) > CONFIG_MAX_BYTES:
        raise DomainValidationError("Configuration is larger than 64 KB.")

    unknown = sorted(set(config) - ALLOWED_KEYS)
    if unknown:
        raise DomainValidationError(f"Unknown configuration key(s): {', '.join(unknown)}.")
    for key in REQUIRED_KEYS:
        if key not in config:
            raise DomainValidationError(f"Missing required configuration key: {key}.")

    schema = config["schema_version"]
    if isinstance(schema, bool) or not isinstance(schema, int) or schema != SCHEMA_VERSION:
        raise DomainValidationError("Unsupported schema_version; expected 1.")

    instructions = config["instructions"]
    if not isinstance(instructions, str) or not instructions.strip():
        raise DomainValidationError("instructions must be a non-blank string.")
    if len(instructions.encode("utf-8")) > INSTRUCTIONS_MAX_BYTES:
        raise DomainValidationError("instructions is larger than 16 KB.")

    for section in OBJECT_SECTIONS:
        if section in config and not isinstance(config[section], dict):
            raise DomainValidationError(f"{section} must be an object.")

    capabilities = config.get("capabilities", [])
    if not isinstance(capabilities, list) or not all(isinstance(c, str) for c in capabilities):
        raise DomainValidationError("capabilities must be a list of strings.")
    if len(capabilities) > CAPABILITIES_MAX:
        raise DomainValidationError("capabilities has too many entries.")
    for name in capabilities:
        if name not in READ_ONLY_CAPABILITIES:
            raise DomainValidationError(f"Capability '{name}' is not permitted.")

    secret_path = _find_secret_like_key(config)
    if secret_path:
        raise DomainValidationError(
            f"Secret-like key '{secret_path}' is not allowed; use a secret-manager reference."
        )

    normalised = {key: deepcopy(default) for key, default in DEFAULTS.items()}
    normalised.update(config)
    return normalised


def _lock_agent(agent: Agent) -> Agent:
    return Agent.objects.select_for_update().get(pk=agent.pk)


def _assert_same_agent(agent: Agent, version: AgentVersion) -> None:
    if version.agent_id != agent.id or version.organisation_id != agent.organisation_id:
        raise DomainValidationError("Version does not belong to this agent.")


def _audit(agent: Agent, event_type: str, actor=None, actor_membership=None) -> None:
    record_domain_event(
        event_type=event_type,
        entity_type="agent",
        entity_ref=str(agent.public_id),
        organisation_id=agent.organisation_id,
        actor_user_id=getattr(actor, "pk", None),
        actor_membership_id=getattr(actor_membership, "pk", None),
        redacted_payload={"status": agent.status, "config_version": agent.config_version},
    )


@transaction.atomic
def create_draft_version(agent, *, configuration=None, source_version=None, created_by=None):
    agent = _lock_agent(agent)
    if agent.status == Agent.Status.ARCHIVED:
        raise DomainValidationError("Cannot create a version for an archived agent.")
    if source_version is not None:
        _assert_same_agent(agent, source_version)
        base = deepcopy(source_version.configuration)
    else:
        base = deepcopy(configuration) if configuration is not None else {}
    normalised = validate_agent_configuration(base, agent.organisation)
    last = (
        AgentVersion.objects.filter(organisation_id=agent.organisation_id, agent=agent).aggregate(
            m=Max("version_number")
        )["m"]
        or 0
    )
    return AgentVersion.objects.create(
        organisation_id=agent.organisation_id,
        agent=agent,
        version_number=last + 1,
        configuration=normalised,
        publication_status=AgentVersion.PublicationStatus.DRAFT,
        created_by=created_by,
    )


def _point_agent_at(agent, version, *, actor, actor_membership, event_type):
    """Set active_version/config_version, preserving paused state; audit."""
    agent.active_version = version
    agent.config_version = version.version_number
    if agent.status == Agent.Status.DRAFT:
        agent.status = Agent.Status.PUBLISHED
    # PAUSED stays PAUSED; PUBLISHED stays PUBLISHED (no silent run-state change).
    if actor is not None:
        agent.updated_by = actor
    agent.save(
        update_fields=["active_version", "config_version", "status", "updated_by", "updated_at"]
    )
    _audit(agent, event_type, actor, actor_membership)
    return agent


@transaction.atomic
def publish_version(agent, version, *, actor=None, actor_membership=None):
    agent = _lock_agent(agent)
    version = AgentVersion.objects.select_for_update().get(pk=version.pk)
    _assert_same_agent(agent, version)
    if agent.status == Agent.Status.ARCHIVED:
        raise DomainValidationError("An archived agent cannot publish a version.")
    if version.publication_status != AgentVersion.PublicationStatus.DRAFT:
        raise DomainValidationError("Only a draft version can be published.")
    version.publication_status = AgentVersion.PublicationStatus.PUBLISHED
    version.published_at = timezone.now()
    version.save(update_fields=["publication_status", "published_at", "updated_at"])
    return _point_agent_at(
        agent,
        version,
        actor=actor,
        actor_membership=actor_membership,
        event_type="agent.version.published",
    )


@transaction.atomic
def activate_version(agent, version, *, actor=None, actor_membership=None):
    agent = _lock_agent(agent)
    version = AgentVersion.objects.select_for_update().get(pk=version.pk)
    _assert_same_agent(agent, version)
    if agent.status == Agent.Status.ARCHIVED:
        raise DomainValidationError("An archived agent cannot be activated.")
    if version.publication_status != AgentVersion.PublicationStatus.PUBLISHED:
        raise DomainValidationError("Only a published version can be activated.")
    return _point_agent_at(
        agent,
        version,
        actor=actor,
        actor_membership=actor_membership,
        event_type="agent.version.activated",
    )


@transaction.atomic
def rollback(agent, version, *, actor=None, actor_membership=None):
    agent = _lock_agent(agent)
    version = AgentVersion.objects.select_for_update().get(pk=version.pk)
    _assert_same_agent(agent, version)
    if agent.status == Agent.Status.ARCHIVED:
        raise DomainValidationError("An archived agent cannot be rolled back.")
    if version.publication_status != AgentVersion.PublicationStatus.PUBLISHED:
        raise DomainValidationError("Rollback target must be a published version.")
    if agent.active_version_id == version.id:
        raise DomainValidationError("That version is already active.")
    if (
        agent.active_version_id is not None
        and version.version_number >= agent.active_version.version_number
    ):
        raise DomainValidationError("Rollback target must be an earlier version.")
    return _point_agent_at(
        agent,
        version,
        actor=actor,
        actor_membership=actor_membership,
        event_type="agent.version.rolled_back",
    )


@transaction.atomic
def pause(agent, *, actor=None, actor_membership=None):
    agent = _lock_agent(agent)
    if agent.status != Agent.Status.PUBLISHED:
        raise DomainValidationError("Only a published agent can be paused.")
    agent.status = Agent.Status.PAUSED
    if actor is not None:
        agent.updated_by = actor
    agent.save(update_fields=["status", "updated_by", "updated_at"])
    _audit(agent, "agent.paused", actor, actor_membership)
    return agent


@transaction.atomic
def resume(agent, *, actor=None, actor_membership=None):
    agent = _lock_agent(agent)
    if agent.status != Agent.Status.PAUSED:
        raise DomainValidationError("Only a paused agent can be resumed.")
    if agent.active_version_id is None:
        raise DomainValidationError("Cannot resume an agent with no active version.")
    agent.status = Agent.Status.PUBLISHED
    if actor is not None:
        agent.updated_by = actor
    agent.save(update_fields=["status", "updated_by", "updated_at"])
    _audit(agent, "agent.resumed", actor, actor_membership)
    return agent


@transaction.atomic
def archive(agent, *, actor=None, actor_membership=None):
    agent = _lock_agent(agent)
    if agent.status == Agent.Status.ARCHIVED:
        raise DomainValidationError("An archived agent cannot be archived again.")
    agent.status = Agent.Status.ARCHIVED
    if actor is not None:
        agent.updated_by = actor
    agent.save(update_fields=["status", "updated_by", "updated_at"])
    _audit(agent, "agent.archived", actor, actor_membership)
    return agent


def find_agent(organisation, public_id):
    """The organisation's agent with this public id, or None (foreign ids too)."""
    return Agent.objects.filter(organisation=organisation, public_id=public_id).first()
