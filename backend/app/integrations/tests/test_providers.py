"""Task 4.13 / 5.10 - provider adapter registry (RED)."""

import pytest

from integrations import providers
from integrations.tests.conftest import FAKE_KEY, FakeProvider


@pytest.mark.unit
def test_production_registry_is_empty_until_a_platform_is_chosen():
    providers.clear_providers()
    assert providers.list_providers() == []
    assert providers.get_provider("shopify") is None


@pytest.mark.unit
def test_register_and_lookup(fake_provider):
    assert providers.get_provider(FAKE_KEY) is fake_provider
    assert [p.key for p in providers.list_providers()] == [FAKE_KEY]


@pytest.mark.unit
def test_duplicate_registration_is_refused(fake_provider):
    with pytest.raises(providers.ProviderRegistrationError):
        providers.register_provider(FakeProvider())


@pytest.mark.unit
@pytest.mark.parametrize("key", ["", "Shop", "1shop", "a", "my shop", "x" * 41])
def test_invalid_provider_keys_are_refused(key):
    provider = FakeProvider()
    provider.key = key
    providers.clear_providers()
    with pytest.raises(providers.ProviderRegistrationError):
        providers.register_provider(provider)


@pytest.mark.unit
@pytest.mark.parametrize(
    "code", ["invalid_credentials", "unreachable", "rate_limited", "unexpected_response"]
)
def test_provider_validation_error_accepts_only_allowlisted_codes(code):
    assert providers.ProviderValidationError(code).code == code


@pytest.mark.unit
def test_unknown_provider_error_code_collapses_to_unexpected_response():
    error = providers.ProviderValidationError("Bearer abc123 leaked")
    assert error.code == "unexpected_response"
    assert "abc123" not in str(error)


@pytest.mark.unit
def test_provider_describe_lists_field_names_only(fake_provider):
    description = providers.describe(fake_provider)
    assert description == {
        "integration_type": FAKE_KEY,
        "display_name": "Fake store",
        "config_fields": ["store_url"],
        "credential_fields": ["api_token"],
    }
