"""Customer-safe shapes for the public widget API (Task 9.05).

Nothing here exposes staff ids, escalation internals, execution ids, message lineage
or idempotency keys. Citations carry the label and display title only.
"""

from rest_framework import serializers

VISITOR_TOKEN_PATTERN = r"\A[A-Za-z0-9_.~-]{16,128}\Z"  # noqa: S105 - a format regex, not a password

# Customer-facing names for the internal conversation statuses.
CUSTOMER_STATUS = {
    "open_ai": "ai",
    "escalated": "waiting_for_staff",
    "human_active": "with_staff",
    "resolved": "resolved",
    "closed": "closed",
}


class StartConversationSerializer(serializers.Serializer):
    visitor_token = serializers.RegexField(
        VISITOR_TOKEN_PATTERN, required=False, allow_blank=False, max_length=128
    )
    display_name = serializers.CharField(required=False, allow_blank=True, max_length=255)
    email = serializers.EmailField(required=False, allow_blank=True, max_length=254)


def customer_status(conversation):
    return CUSTOMER_STATUS[conversation.status]


def message_data(message):
    citations = []
    if message.sender_type == "agent":
        citations = [
            {"label": item.get("label", ""), "display_title": item.get("display_title", "")}
            for item in message.citations or []
            if isinstance(item, dict)
        ]
    return {
        "message_id": str(message.public_id),
        "sequence_number": message.sequence_number,
        "sender_type": message.sender_type,
        "content": message.content,
        "created_at": message.created_at,
        "citations": citations,
    }


def outcome_data(conversation, result):
    return {
        "status": result.status,
        "conversation_status": customer_status(conversation),
        "message": message_data(result.customer_message),
        "replies": [message_data(m) for m in result.replies],
    }


class _Strict(serializers.Serializer):
    """Refuses fields it does not declare."""

    def to_internal_value(self, data):
        extra = set(data) - set(self.fields) if hasattr(data, "keys") else set()
        if extra:
            raise serializers.ValidationError({name: "Unknown field." for name in sorted(extra)})
        return super().to_internal_value(data)


class WidgetConfigCreateSerializer(_Strict):
    agent_id = serializers.UUIDField()
    allowed_origins = serializers.ListField(child=serializers.CharField(), allow_empty=True)


class WidgetConfigUpdateSerializer(_Strict):
    allowed_origins = serializers.ListField(child=serializers.CharField(), required=False)
    is_active = serializers.BooleanField(required=False)

    def validate(self, attrs):
        if not attrs:
            raise serializers.ValidationError("Send allowed_origins or is_active.")
        return attrs


class WidgetConfigSerializer(serializers.Serializer):
    widget_id = serializers.UUIDField(source="public_id")
    agent_id = serializers.UUIDField(source="agent.public_id")
    widget_key = serializers.CharField()
    allowed_origins = serializers.ListField(child=serializers.CharField())
    is_active = serializers.BooleanField()
    created_at = serializers.DateTimeField()
    updated_at = serializers.DateTimeField()
