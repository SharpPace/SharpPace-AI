"""Task 6.01 — configuration loads from AI_* environment, secrets required."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from src.infrastructure.config import Settings, get_settings


@pytest.mark.unit
def test_settings_read_from_ai_prefixed_env(monkeypatch):
    """Settings are populated from AI_-prefixed environment variables."""
    monkeypatch.setenv("AI_INTERNAL_TOKEN", "env-token-value-abcdef0123456789")
    monkeypatch.setenv("AI_BEDROCK_MODEL_ID", "us.anthropic.claude-sonnet-test-v1:0")
    monkeypatch.setenv("AI_BEDROCK_REGION", "eu-west-2")
    monkeypatch.setenv("AI_DEBUG", "false")
    get_settings.cache_clear()
    s = get_settings()
    assert s.internal_token.get_secret_value() == "env-token-value-abcdef0123456789"
    assert s.bedrock_model_id == "us.anthropic.claude-sonnet-test-v1:0"
    assert s.bedrock_region == "eu-west-2"
    assert s.ai_debug is False


@pytest.mark.unit
@pytest.mark.security
def test_internal_token_is_not_exposed_in_repr(monkeypatch):
    """The HMAC secret is held as SecretStr and never shown in repr/str."""
    monkeypatch.setenv("AI_INTERNAL_TOKEN", "env-token-value-abcdef0123456789")
    monkeypatch.setenv("AI_BEDROCK_MODEL_ID", "x")
    monkeypatch.setenv("AI_BEDROCK_REGION", "eu-west-2")
    get_settings.cache_clear()
    s = get_settings()
    assert "env-token-value-abcdef0123456789" not in repr(s)


@pytest.mark.unit
def test_settings_missing_internal_token_is_an_error(monkeypatch):
    """The HMAC shared secret is mandatory; construction fails without it."""
    monkeypatch.delenv("AI_INTERNAL_TOKEN", raising=False)
    monkeypatch.setenv("AI_BEDROCK_MODEL_ID", "x")
    monkeypatch.setenv("AI_BEDROCK_REGION", "eu-west-2")
    get_settings.cache_clear()
    with pytest.raises(ValidationError):
        get_settings()


@pytest.mark.unit
@pytest.mark.security
def test_short_internal_token_is_rejected():
    """A token shorter than 16 characters is rejected."""
    with pytest.raises(ValidationError):
        Settings(
            internal_token="tooshort",
            bedrock_model_id="x",
            bedrock_region="eu-west-2",
        )


@pytest.mark.unit
def test_get_settings_is_cached(monkeypatch):
    """get_settings returns one cached instance per process."""
    monkeypatch.setenv("AI_INTERNAL_TOKEN", "env-token-value-abcdef0123456789")
    monkeypatch.setenv("AI_BEDROCK_MODEL_ID", "x")
    monkeypatch.setenv("AI_BEDROCK_REGION", "eu-west-2")
    get_settings.cache_clear()
    assert get_settings() is get_settings()


@pytest.mark.unit
def test_debug_default_is_false():
    """ai_debug defaults to False so docs and verbose errors are off by default."""
    s = Settings(
        internal_token="t" * 24,
        bedrock_model_id="x",
        bedrock_region="eu-west-2",
    )
    assert s.ai_debug is False


@pytest.mark.unit
def test_out_of_range_temperature_is_rejected():
    """Bounded numeric fields reject out-of-range values."""
    with pytest.raises(ValidationError):
        Settings(
            internal_token="t" * 24,
            bedrock_model_id="x",
            bedrock_region="eu-west-2",
            llm_temperature=5.0,
        )
