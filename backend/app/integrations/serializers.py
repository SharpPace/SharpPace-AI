"""Serializers for the integration API (Task 5.10).

Output is an allowlist: the credential reference and credentials are never serialised.
Input is shaped here; provider-specific validation of ``config`` and ``credentials``
happens in the service, through the provider's own serializers.
"""

from rest_framework import serializers


class IntegrationConnectionSerializer(serializers.Serializer):
    connection_id = serializers.UUIDField(source="public_id", read_only=True)
    integration_type = serializers.CharField(read_only=True)
    name = serializers.CharField(read_only=True)
    status = serializers.CharField(read_only=True)
    config = serializers.JSONField(read_only=True)
    credential_version = serializers.IntegerField(read_only=True)
    last_validated_at = serializers.DateTimeField(read_only=True)
    last_successful_sync_at = serializers.DateTimeField(read_only=True)
    last_error_code = serializers.CharField(read_only=True)
    last_error_at = serializers.DateTimeField(read_only=True)
    created_at = serializers.DateTimeField(read_only=True)


class ConnectSerializer(serializers.Serializer):
    integration_type = serializers.CharField(max_length=40)
    name = serializers.CharField(max_length=255)
    config = serializers.JSONField()
    credentials = serializers.JSONField(write_only=True)


class RotateCredentialsSerializer(serializers.Serializer):
    credentials = serializers.JSONField(write_only=True)


class AvailableIntegrationSerializer(serializers.Serializer):
    integration_type = serializers.CharField(read_only=True)
    display_name = serializers.CharField(read_only=True)
    config_fields = serializers.ListField(child=serializers.CharField(), read_only=True)
    credential_fields = serializers.ListField(child=serializers.CharField(), read_only=True)
