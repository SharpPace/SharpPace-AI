"""Provider selection dependency, cached on app.state (overridable in tests)."""

from __future__ import annotations

from starlette.requests import Request

from src.infrastructure.config import Settings
from src.modules.llm.bedrock import BedrockProvider
from src.modules.llm.provider import LLMConfig, LLMProvider


def config_from_settings(settings: Settings) -> LLMConfig:
    return LLMConfig(
        model_id=settings.bedrock_model_id,
        region=settings.bedrock_region,
        max_output_tokens=settings.llm_max_output_tokens,
        temperature=settings.llm_temperature,
        top_p=settings.llm_top_p,
        timeout_seconds=settings.llm_timeout_seconds,
        max_retries=settings.llm_max_retries,
    )


def get_llm_provider(request: Request) -> LLMProvider:
    """Return the cached provider on app.state. Tests override this dependency."""
    provider: LLMProvider | None = getattr(request.app.state, "llm_provider", None)
    if provider is not None:
        return provider
    settings: Settings = request.app.state.settings
    if settings.llm_provider == "bedrock":
        provider = BedrockProvider()
        request.app.state.llm_provider = provider
        return provider
    raise RuntimeError(f"unsupported LLM provider: {settings.llm_provider}")
