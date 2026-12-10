"""Read-only serializers for the audit API (Task 5.11). Output is an allowlist.

Never returns: raw user ids, the authorization `context`, or any field not listed here.
"""

from rest_framework import serializers


class AuthorizationEventSerializer(serializers.Serializer):
    event_id = serializers.UUIDField(source="public_id", read_only=True)
    occurred_at = serializers.DateTimeField(read_only=True)
    event_type = serializers.CharField(read_only=True)
    target_type = serializers.CharField(read_only=True)
    target_ref = serializers.CharField(read_only=True)
    actor_membership_id = serializers.SerializerMethodField()

    def get_actor_membership_id(self, obj):
        membership = obj.actor_membership
        return str(membership.public_id) if membership is not None else None


class DomainEventSerializer(serializers.Serializer):
    event_id = serializers.UUIDField(source="public_id", read_only=True)
    occurred_at = serializers.DateTimeField(read_only=True)
    event_type = serializers.CharField(read_only=True)
    entity_type = serializers.CharField(read_only=True)
    entity_ref = serializers.CharField(read_only=True)
    actor_type = serializers.CharField(read_only=True)
    correlation_id = serializers.CharField(read_only=True)
    redacted_payload = serializers.JSONField(read_only=True)
