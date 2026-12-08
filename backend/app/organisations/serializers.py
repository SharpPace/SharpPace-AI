"""Serializers for the organisations API (Task 3.14)."""

from rest_framework import serializers


class OrganisationMembershipSummarySerializer(serializers.Serializer):
    organisation_id = serializers.UUIDField(source="organisation.public_id", read_only=True)
    name = serializers.CharField(source="organisation.name", read_only=True)
    slug = serializers.CharField(source="organisation.slug", read_only=True)
    organisation_status = serializers.CharField(source="organisation.status", read_only=True)
    membership_status = serializers.CharField(source="status", read_only=True)
    joined_at = serializers.DateTimeField(read_only=True)


class MemberSerializer(serializers.Serializer):
    membership_id = serializers.UUIDField(source="public_id", read_only=True)
    email = serializers.EmailField(source="user.email", read_only=True)
    status = serializers.CharField(read_only=True)
    joined_at = serializers.DateTimeField(read_only=True)


class SelectOrganisationSerializer(serializers.Serializer):
    organisation_id = serializers.UUIDField()


class InvitationCreateSerializer(serializers.Serializer):
    email = serializers.EmailField()


class InvitationSerializer(serializers.Serializer):
    invitation_id = serializers.UUIDField(source="public_id", read_only=True)
    invited_email = serializers.EmailField(read_only=True)
    status = serializers.CharField(read_only=True)
    expires_at = serializers.DateTimeField(read_only=True)


class AcceptInvitationSerializer(serializers.Serializer):
    token = serializers.CharField()
