"""Provider failures as domain exceptions, decoupled from botocore."""

from __future__ import annotations


class ProviderError(Exception):
    """Base provider failure."""

    category = "provider_error"


class ProviderTimeout(ProviderError):
    category = "provider_timeout"


class ProviderThrottled(ProviderError):
    category = "provider_throttled"


class ProviderUnavailable(ProviderError):
    """Transient provider-side failure (outage, internal error, model not ready)."""

    category = "provider_unavailable"


class ProviderAuthError(ProviderError):
    category = "provider_auth"


class ProviderInvalidRequest(ProviderError):
    category = "provider_invalid_request"
