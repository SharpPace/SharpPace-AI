"""Task 4.02 — agent configuration validation tests (RED).

Written before implementation (CLAUDE.md section 4, step 4). The validator lives in
`agents/services.py`, which does not exist yet, so this module fails at import with
ModuleNotFoundError. That is the expected red state.

Behaviour encoded here, from the approved consolidated Phase 4 proposal §7:

- Required keys: schema_version (must be 1), instructions (non-empty string),
  response (object).
- Optional keys with defaults: behaviour {}, capabilities [], knowledge {},
  escalation {}. The validator returns the normalised configuration with defaults filled.
- Unknown keys are rejected by name (deny by default).
- Capabilities must be a list drawn from the read-only allowlist. The allowlist
  constant READ_ONLY_CAPABILITIES is a new 4.02 name; it is confirmed at incorporation.
- Secret-like key names are rejected at any depth. Real credentials are never
  stored in configuration (ERD §7, CLAUDE.md §6).
- Size limits: instructions <= 16 KB, serialised configuration <= 64 KB,
  capabilities <= 64 entries.
- Every rejection raises DomainValidationError with a safe message that never echoes
  the offending value.

Cross-model existence checks for knowledge and escalation references are deferred
(Phase 7 and Phase 9) and are not tested here.
"""

import json

import pytest
from django.apps import apps

# RED: this import fails until agents/services.py exists (4.02 incorporation).
from agents.services import READ_ONLY_CAPABILITIES, validate_agent_configuration
from core.exceptions import DomainValidationError

INSTRUCTIONS_LIMIT = 16 * 1024
CONFIG_LIMIT = 64 * 1024
CAPABILITY_LIMIT = 64


def _valid(**overrides):
    config = {
        "schema_version": 1,
        "instructions": "Answer order questions politely.",
        "response": {},
    }
    config.update(overrides)
    return config


def _org():
    organisation_model = apps.get_model("organisations", "Organisation")
    return organisation_model.objects.create(name="Acme Retail", slug="acme-retail")


# --- Accepted shapes --------------------------------------------------------


@pytest.mark.django_db
def test_minimal_valid_configuration_is_accepted_and_normalised():
    result = validate_agent_configuration(_valid(), _org())
    assert result["schema_version"] == 1
    assert result["instructions"] == "Answer order questions politely."
    assert result["response"] == {}


@pytest.mark.django_db
def test_optional_keys_are_filled_with_defaults():
    result = validate_agent_configuration(_valid(), _org())
    assert result["behaviour"] == {}
    assert result["capabilities"] == []
    assert result["knowledge"] == {}
    assert result["escalation"] == {}


@pytest.mark.django_db
def test_every_read_only_capability_in_the_allowlist_is_accepted():
    config = _valid(capabilities=sorted(READ_ONLY_CAPABILITIES))
    result = validate_agent_configuration(config, _org())
    assert result["capabilities"] == sorted(READ_ONLY_CAPABILITIES)


@pytest.mark.django_db
def test_instructions_at_the_size_limit_are_accepted():
    result = validate_agent_configuration(_valid(instructions="a" * INSTRUCTIONS_LIMIT), _org())
    assert len(result["instructions"]) == INSTRUCTIONS_LIMIT


# --- Shape: required keys, type, and unknown keys --------------------------


@pytest.mark.django_db
@pytest.mark.parametrize("missing", ["schema_version", "instructions", "response"])
def test_each_required_key_is_mandatory(missing):
    config = _valid()
    del config[missing]
    with pytest.raises(DomainValidationError):
        validate_agent_configuration(config, _org())


@pytest.mark.django_db
@pytest.mark.parametrize("value", [None, [], "1", 2])
def test_schema_version_must_be_exactly_one(value):
    with pytest.raises(DomainValidationError):
        validate_agent_configuration(_valid(schema_version=value), _org())


@pytest.mark.django_db
@pytest.mark.parametrize("config", [[], "config", 7, None])
def test_configuration_must_be_a_json_object(config):
    with pytest.raises(DomainValidationError):
        validate_agent_configuration(config, _org())


@pytest.mark.django_db
def test_unknown_top_level_key_is_rejected_and_named():
    with pytest.raises(DomainValidationError, match="unexpected_flag"):
        validate_agent_configuration(_valid(unexpected_flag=True), _org())


@pytest.mark.django_db
@pytest.mark.parametrize("value", ["", "   ", None, 42])
def test_instructions_must_be_a_non_blank_string(value):
    with pytest.raises(DomainValidationError):
        validate_agent_configuration(_valid(instructions=value), _org())


@pytest.mark.django_db
def test_instructions_over_the_size_limit_are_rejected():
    with pytest.raises(DomainValidationError):
        validate_agent_configuration(_valid(instructions="a" * (INSTRUCTIONS_LIMIT + 1)), _org())


@pytest.mark.django_db
@pytest.mark.parametrize("key", ["behaviour", "knowledge", "escalation", "response"])
def test_object_sections_must_be_objects(key):
    with pytest.raises(DomainValidationError):
        validate_agent_configuration(_valid(**{key: ["not", "an", "object"]}), _org())


# --- Capabilities -----------------------------------------------------------


@pytest.mark.django_db
def test_capability_outside_the_read_only_allowlist_is_rejected():
    with pytest.raises(DomainValidationError, match="issue_refund"):
        validate_agent_configuration(_valid(capabilities=["issue_refund"]), _org())


@pytest.mark.django_db
def test_capabilities_must_be_a_list_of_strings():
    organisation = _org()
    with pytest.raises(DomainValidationError):
        validate_agent_configuration(_valid(capabilities="read_orders"), organisation)
    with pytest.raises(DomainValidationError):
        validate_agent_configuration(_valid(capabilities=[1]), organisation)


@pytest.mark.django_db
def test_more_than_the_capability_limit_is_rejected():
    too_many = [f"cap_{i}" for i in range(CAPABILITY_LIMIT + 1)]
    with pytest.raises(DomainValidationError):
        validate_agent_configuration(_valid(capabilities=too_many), _org())


# --- Secrets ----------------------------------------------------------------


@pytest.mark.django_db
@pytest.mark.parametrize("key", ["api_key", "client_secret", "auth_token", "db_password"])
def test_secret_like_top_level_key_is_rejected(key):
    with pytest.raises(DomainValidationError):
        validate_agent_configuration(_valid(**{key: "value"}), _org())


@pytest.mark.django_db
def test_secret_like_key_is_rejected_at_any_depth():
    config = _valid(behaviour={"tone": "warm", "llm": {"openai_api_key": "x"}})
    with pytest.raises(DomainValidationError):
        validate_agent_configuration(config, _org())


@pytest.mark.django_db
def test_secret_rejection_message_never_echoes_the_secret_value():
    secret = "sk-live-do-not-leak-1234567890"  # noqa: S105 - test fixture, not a real secret
    with pytest.raises(DomainValidationError) as excinfo:
        validate_agent_configuration(_valid(api_key=secret), _org())
    assert secret not in str(excinfo.value)


# --- Size limits ------------------------------------------------------------


@pytest.mark.django_db
def test_serialised_configuration_over_64_kb_is_rejected():
    # Each entry is under the per-field limits, so only the total size can trip.
    filler = {f"note_{i}": "x" * 1000 for i in range(80)}
    config = _valid(behaviour=filler)
    assert len(json.dumps(config)) > CONFIG_LIMIT
    with pytest.raises(DomainValidationError):
        validate_agent_configuration(config, _org())
