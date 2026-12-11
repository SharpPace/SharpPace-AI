"""Task 8.04 - hop-2 settings: keys for requests arriving from the planner.

RED phase: ``Settings.planner_to_agent_keys`` does not exist yet.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from tests.conftest import INTERNAL_TOKEN
from tests.hop2 import HOP2_KEY, HOP2_KEY_B, make_settings


@pytest.mark.unit
def test_keys_default_to_none_so_existing_deployments_still_boot():
    from src.infrastructure.config import Settings

    settings = Settings(
        internal_token=INTERNAL_TOKEN,
        bedrock_model_id="m",
        bedrock_region="eu-west-2",
    )
    assert settings.planner_to_agent_keys is None


@pytest.mark.unit
def test_valid_keys_are_accepted_and_kept_secret():
    settings = make_settings(planner_to_agent_keys={"k1": HOP2_KEY, "k2": HOP2_KEY_B})
    assert set(settings.planner_to_agent_keys) == {"k1", "k2"}
    assert HOP2_KEY not in repr(settings)
    assert HOP2_KEY not in settings.model_dump_json()


@pytest.mark.unit
@pytest.mark.security
@pytest.mark.parametrize(
    "keys",
    [
        {},
        {"k1": "short"},
        {
            "k1": HOP2_KEY,
            "k2": HOP2_KEY_B,
            "k3": "planner-to-agent-key-c-0123456789abcdef",
        },
        {"": HOP2_KEY},
        {"x" * 65: HOP2_KEY},
    ],
)
def test_invalid_key_sets_are_refused(keys):
    with pytest.raises(ValidationError):
        make_settings(planner_to_agent_keys=keys)


@pytest.mark.unit
@pytest.mark.security
def test_hop2_key_must_differ_from_the_django_hop_token():
    """A leaked Django token must not authenticate as the planner."""
    with pytest.raises(ValidationError):
        make_settings(planner_to_agent_keys={"k1": INTERNAL_TOKEN})


@pytest.mark.unit
def test_hop2_secrets_helper_returns_plain_strings_for_the_verifier():
    settings = make_settings()
    assert settings.hop2_secrets() == {"k1": HOP2_KEY}


@pytest.mark.unit
def test_hop2_secrets_helper_is_empty_when_unconfigured():
    settings = make_settings(planner_to_agent_keys=None)
    assert settings.hop2_secrets() == {}


@pytest.mark.unit
def test_keys_are_read_from_the_environment_as_json(monkeypatch):
    from src.infrastructure.config import Settings

    monkeypatch.setenv("AI_INTERNAL_TOKEN", INTERNAL_TOKEN)
    monkeypatch.setenv("AI_BEDROCK_MODEL_ID", "m")
    monkeypatch.setenv("AI_BEDROCK_REGION", "eu-west-2")
    monkeypatch.setenv("AI_PLANNER_TO_AGENT_KEYS", f'{{"k1": "{HOP2_KEY}"}}')
    assert Settings(_env_file=None).hop2_secrets() == {"k1": HOP2_KEY}
