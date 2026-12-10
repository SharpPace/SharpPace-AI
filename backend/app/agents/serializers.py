"""Serializers for the agent API (Task 5.05)."""

from rest_framework import serializers

from agents.models import Agent


class AgentSerializer(serializers.Serializer):
    agent_id = serializers.UUIDField(source="public_id", read_only=True)
    name = serializers.CharField(read_only=True)
    description = serializers.CharField(read_only=True)
    agent_type = serializers.CharField(read_only=True)
    status = serializers.CharField(read_only=True)
    config_version = serializers.IntegerField(read_only=True)


class AgentCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=255)
    description = serializers.CharField(required=False, allow_blank=True, default="")
    agent_type = serializers.ChoiceField(
        choices=Agent.AgentType.choices, default=Agent.AgentType.SUPPORT
    )


class AgentUpdateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=255, required=False)
    description = serializers.CharField(required=False, allow_blank=True)


class AgentVersionSerializer(serializers.Serializer):
    version_id = serializers.UUIDField(source="public_id", read_only=True)
    version_number = serializers.IntegerField(read_only=True)
    publication_status = serializers.CharField(read_only=True)
    configuration = serializers.JSONField(read_only=True)
    published_at = serializers.DateTimeField(read_only=True)


class AgentVersionCreateSerializer(serializers.Serializer):
    configuration = serializers.JSONField()
