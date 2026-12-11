"""Task 6.08 gap A — production LLM provider resolution (no override)."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

import pytest

from src.modules.llm.bedrock import BedrockProvider
from src.modules.llm.dependencies import get_llm_provider


def _request(settings):
    """Minimal stand-in exposing only what get_llm_provider reads."""
    return SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(settings=settings))
    )


@pytest.mark.unit
def test_default_resolution_returns_bedrock_provider(settings):
    """A1: with no override, the configured provider is Bedrock."""
    provider = get_llm_provider(_request(settings))
    assert isinstance(provider, BedrockProvider)


@pytest.mark.unit
def test_resolved_provider_is_cached_on_app_state(settings):
    """A2: repeated resolution returns the same instance."""
    request = _request(settings)
    first = get_llm_provider(request)
    second = get_llm_provider(request)
    assert first is second


@pytest.mark.unit
@pytest.mark.security
def test_unsupported_provider_fails_closed(settings):
    """A3: an unknown provider name raises rather than silently falling back."""
    unsupported = settings.model_copy(update={"llm_provider": "openai"})
    with pytest.raises(RuntimeError, match="unsupported LLM provider"):
        get_llm_provider(_request(unsupported))


@pytest.mark.unit
@pytest.mark.security
def test_constructing_the_provider_makes_no_aws_call(settings):
    """A4: the Bedrock client is created lazily; resolution alone calls no AWS API."""
    with patch("boto3.client") as factory:
        get_llm_provider(_request(settings))
    factory.assert_not_called()
