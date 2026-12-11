"""Provider adapter registry for integrations (Tasks 4.13, 5.10).

The first e-commerce platform is an open decision (CLAUDE.md section 3), so production
registers no provider yet. A provider names its type, declares DRF serializers for its
non-secret configuration and for its credentials, and implements
``validate_connection``. It reports failure only through ``ProviderValidationError`` with
an allowlisted code, so provider error text and credentials never reach the database,
the audit trail or an API response.
"""

import re

ERROR_CODES = frozenset(
    {"invalid_credentials", "unreachable", "rate_limited", "unexpected_response"}
)
FALLBACK_ERROR_CODE = "unexpected_response"
_KEY_RE = re.compile(r"^[a-z][a-z0-9_]{1,39}$")

_registry = {}


class ProviderRegistrationError(Exception):
    """A provider is invalid or already registered."""


class ProviderValidationError(Exception):
    """The provider rejected the connection. ``code`` is always one of ERROR_CODES."""

    def __init__(self, code):
        self.code = code if code in ERROR_CODES else FALLBACK_ERROR_CODE
        super().__init__(self.code)


def register_provider(provider):
    if not isinstance(provider.key, str) or not _KEY_RE.fullmatch(provider.key):
        raise ProviderRegistrationError("Invalid provider key.")
    if provider.key in _registry:
        raise ProviderRegistrationError("Provider already registered.")
    _registry[provider.key] = provider


def get_provider(key):
    return _registry.get(key)


def list_providers():
    return [_registry[key] for key in sorted(_registry)]


def clear_providers():
    _registry.clear()


def describe(provider):
    """Public description of a provider: field names only, never values."""
    return {
        "integration_type": provider.key,
        "display_name": provider.display_name,
        "config_fields": list(provider.config_serializer().fields),
        "credential_fields": list(provider.credential_serializer().fields),
    }
