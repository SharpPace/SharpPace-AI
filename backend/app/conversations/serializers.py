"""Staff conversation API serializers (Task 5.07). Validate input and shape output only."""

import re

from rest_framework import serializers

from conversations.models import MESSAGE_MAX_LENGTH, Conversation
from conversations.services import customer_summary
from core.members import parse_assigned_filter

IDEMPOTENCY_KEY_PATTERN = re.compile(r"[\x21-\x7E]{1,128}")


class ConversationSerializer(serializers.Serializer):
    conversation_id = serializers.UUIDField(source="public_id", read_only=True)
    status = serializers.CharField(read_only=True)
    ai_paused = serializers.BooleanField(read_only=True)
    handling_mode = serializers.CharField(read_only=True)
    channel = serializers.CharField(read_only=True)
    resolution_signal = serializers.CharField(read_only=True)
    resolved_at = serializers.DateTimeField(read_only=True)
    created_at = serializers.DateTimeField(read_only=True)
    last_message_at = serializers.DateTimeField(read_only=True)
    assigned_to = serializers.SerializerMethodField()
    customer = serializers.SerializerMethodField()

    def get_assigned_to(self, obj):
        return str(obj.assigned_to.public_id) if obj.assigned_to_id else None

    def get_customer(self, obj):
        return customer_summary(obj.customer)


class MessageSerializer(serializers.Serializer):
    """Staff view of a message: lineage included, idempotency key never."""

    message_id = serializers.UUIDField(source="public_id", read_only=True)
    sequence_number = serializers.IntegerField(read_only=True)
    sender_type = serializers.CharField(read_only=True)
    sender_id = serializers.SerializerMethodField()
    content = serializers.CharField(read_only=True)
    delivery_status = serializers.CharField(read_only=True)
    created_at = serializers.DateTimeField(read_only=True)
    correlation_id = serializers.CharField(read_only=True)
    root_execution_id = serializers.CharField(read_only=True)
    agent_id = serializers.CharField(read_only=True)
    agent_version = serializers.CharField(read_only=True)
    answer_status = serializers.CharField(read_only=True, allow_null=True)
    citations = serializers.JSONField(read_only=True)
    response_latency_ms = serializers.IntegerField(read_only=True, allow_null=True)
    ai_execution_status = serializers.CharField(read_only=True, allow_null=True)

    def get_sender_id(self, obj):
        return str(obj.sender_membership.public_id) if obj.sender_membership_id else None


class ConversationFilterSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=Conversation.Status.choices, required=False)
    handling_mode = serializers.ChoiceField(
        choices=Conversation.HandlingMode.choices, required=False
    )
    escalated = serializers.BooleanField(required=False)
    assigned = serializers.CharField(required=False)

    def validate_assigned(self, value):
        return parse_assigned_filter(value)


class ReplySerializer(serializers.Serializer):
    content = serializers.CharField(max_length=MESSAGE_MAX_LENGTH, trim_whitespace=False)

    def validate_content(self, value):
        if not value.strip():
            raise serializers.ValidationError("A reply cannot be blank.")
        return value


class ConversationUpdateSerializer(serializers.Serializer):
    """PATCH takes exactly one operation: assigned_to, status or return_to_ai."""

    OPERATIONS = ("assigned_to", "status", "return_to_ai")

    assigned_to = serializers.UUIDField(required=False, allow_null=True)
    status = serializers.ChoiceField(
        choices=["resolved", "closed", "open_ai", "human_active"], required=False
    )
    return_to_ai = serializers.BooleanField(required=False)

    def validate(self, attrs):
        if len(attrs) != 1:
            raise serializers.ValidationError(
                "Send exactly one of assigned_to, status or return_to_ai."
            )
        if attrs.get("return_to_ai") is False:
            raise serializers.ValidationError({"return_to_ai": "Only true is accepted."})
        return attrs


def parse_idempotency_key(raw):
    """Return the validated header value ('' when absent); raise ValidationError if malformed."""
    if raw is None:
        return ""
    if not IDEMPOTENCY_KEY_PATTERN.fullmatch(raw):
        raise serializers.ValidationError(
            {"idempotency_key": "Use 1 to 128 printable ASCII characters."}
        )
    return raw
