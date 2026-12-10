"""Serializers for the role API (Task 5.04)."""

from rest_framework import serializers

ROLE_KEY_PATTERN = r"^[a-z][a-z0-9-]{1,63}$"


class RoleSerializer(serializers.Serializer):
    role_id = serializers.UUIDField(source="public_id", read_only=True)
    role_key = serializers.CharField(read_only=True)
    name = serializers.CharField(read_only=True)
    description = serializers.CharField(read_only=True)
    is_system = serializers.BooleanField(read_only=True)
    status = serializers.CharField(read_only=True)


class RoleCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=100)
    role_key = serializers.RegexField(ROLE_KEY_PATTERN, max_length=64)
    description = serializers.CharField(
        max_length=255, required=False, allow_blank=True, default=""
    )


class RoleUpdateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=100, required=False)
    description = serializers.CharField(max_length=255, required=False, allow_blank=True)


class RolePermissionsSerializer(serializers.Serializer):
    permission_keys = serializers.ListField(
        child=serializers.CharField(max_length=100),
        allow_empty=True,
        max_length=200,
    )
