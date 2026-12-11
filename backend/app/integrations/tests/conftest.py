"""Shared fixtures for the integrations tests (Tasks 4.13, 8.11, 5.10).

The production provider registry is empty (owner decision, 2026-12-11: platform-neutral
until the first e-commerce platform is chosen). Tests register one fake provider and
the in-memory secret store, and restore both afterwards.
"""

import pytest
from rest_framework import serializers

from integrations import providers, secret_store

FAKE_KEY = "fake_store"
FAKE_TOKEN = "tok-live-ABCDEF0123456789-SENSITIVE"  # noqa: S105 - test fixture


class FakeConfigSerializer(serializers.Serializer):
    store_url = serializers.URLField(max_length=200)

    def to_internal_value(self, data):
        unknown = set(data) - set(self.fields)
        if unknown:
            raise serializers.ValidationError({"non_field_errors": ["Unknown fields."]})
        return super().to_internal_value(data)


class FakeCredentialSerializer(serializers.Serializer):
    api_token = serializers.CharField(max_length=200, trim_whitespace=False)

    def to_internal_value(self, data):
        unknown = set(data) - set(self.fields)
        if unknown:
            raise serializers.ValidationError({"non_field_errors": ["Unknown fields."]})
        return super().to_internal_value(data)


class FakeProvider:
    """Test provider. ``outcome`` is None for success or a provider error code."""

    key = FAKE_KEY
    display_name = "Fake store"
    config_serializer = FakeConfigSerializer
    credential_serializer = FakeCredentialSerializer

    def __init__(self):
        self.outcome = None
        self.raise_unexpected = False
        self.calls = []

    def validate_connection(self, config, credentials):
        self.calls.append((dict(config), dict(credentials)))
        if self.raise_unexpected:
            raise RuntimeError(f"boom with {credentials.get('api_token')}")
        if self.outcome is not None:
            raise providers.ProviderValidationError(self.outcome)


@pytest.fixture
def fake_provider():
    provider = FakeProvider()
    providers.clear_providers()
    providers.register_provider(provider)
    yield provider
    providers.clear_providers()


@pytest.fixture
def store(settings):
    """The active secret store: an in-memory backend, fresh for each test."""
    settings.CREDENTIAL_STORE_BACKEND = "memory"
    secret_store.get_secret_store.cache_clear()
    yield secret_store.get_secret_store()
    secret_store.get_secret_store.cache_clear()
