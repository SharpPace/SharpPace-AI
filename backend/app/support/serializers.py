"""Staff ticket API serializers (Task 5.08). Validate input and shape output only."""

from rest_framework import serializers

from conversations.services import customer_summary
from core.members import parse_assigned_filter
from support.models import SUMMARY_MAX_LENGTH, ApprovalRequest, HumanEscalation, SupportTicket
from support.services import CATEGORY_MAX_LENGTH


class TicketSerializer(serializers.Serializer):
    ticket_id = serializers.UUIDField(source="public_id", read_only=True)
    ticket_number = serializers.IntegerField(read_only=True)
    status = serializers.CharField(read_only=True)
    priority = serializers.CharField(read_only=True)
    source = serializers.CharField(read_only=True)
    category = serializers.CharField(read_only=True, allow_null=True)
    summary = serializers.CharField(read_only=True)
    resolution_notes = serializers.CharField(read_only=True)
    resolved_at = serializers.DateTimeField(read_only=True)
    created_at = serializers.DateTimeField(read_only=True)
    updated_at = serializers.DateTimeField(read_only=True)
    assigned_to = serializers.SerializerMethodField()
    conversation_id = serializers.SerializerMethodField()
    customer = serializers.SerializerMethodField()

    def get_assigned_to(self, obj):
        return str(obj.assigned_to.public_id) if obj.assigned_to_id else None

    def get_conversation_id(self, obj):
        return str(obj.conversation.public_id) if obj.conversation_id else None

    def get_customer(self, obj):
        return customer_summary(obj.customer)


class TicketFilterSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=SupportTicket.Status.choices, required=False)
    priority = serializers.ChoiceField(choices=SupportTicket.Priority.choices, required=False)
    source = serializers.ChoiceField(choices=SupportTicket.Source.choices, required=False)
    assigned = serializers.CharField(required=False)
    conversation_id = serializers.UUIDField(required=False)

    def validate_assigned(self, value):
        return parse_assigned_filter(value)


def _nonblank(value):
    if not value.strip():
        raise serializers.ValidationError("This field may not be blank.")
    return value


class TicketCreateSerializer(serializers.Serializer):
    """Only these fields are read; source, status and number are set by the server."""

    conversation_id = serializers.UUIDField(required=False)
    customer_id = serializers.UUIDField(required=False)
    summary = serializers.CharField(
        max_length=SUMMARY_MAX_LENGTH, trim_whitespace=False, validators=[_nonblank]
    )
    priority = serializers.ChoiceField(choices=SupportTicket.Priority.choices, required=False)
    category = serializers.CharField(
        max_length=CATEGORY_MAX_LENGTH, required=False, allow_null=True, allow_blank=True
    )
    assigned_to = serializers.UUIDField(required=False, allow_null=True)

    def validate(self, attrs):
        if "conversation_id" not in attrs and "customer_id" not in attrs:
            raise serializers.ValidationError("Send a conversation_id or a customer_id.")
        return attrs


class TicketUpdateSerializer(serializers.Serializer):
    """Only these four fields are changeable; anything else in the body is ignored."""

    assigned_to = serializers.UUIDField(required=False, allow_null=True)
    priority = serializers.ChoiceField(choices=SupportTicket.Priority.choices, required=False)
    status = serializers.ChoiceField(choices=SupportTicket.Status.choices, required=False)
    resolution_notes = serializers.CharField(
        max_length=SUMMARY_MAX_LENGTH, required=False, allow_blank=True, trim_whitespace=False
    )

    def validate(self, attrs):
        if not attrs:
            raise serializers.ValidationError(
                "Send assigned_to, priority, status or resolution_notes."
            )
        return attrs


# --- Escalations and approvals (Task 5.09) --------------------------------------

NOTE_MAX_LENGTH = 500
# Triggers staff may pick when escalating by hand; the rest come from the AI runtime.
STAFF_TRIGGERS = ("uncertain", "customer_request", "sensitive")
STAFF_STATUS_MOVES = ("in_progress", "resolved", "reopened")


def _public_id(related, present):
    return str(related.public_id) if present else None


class EscalationSerializer(serializers.Serializer):
    escalation_id = serializers.UUIDField(source="public_id", read_only=True)
    conversation_id = serializers.SerializerMethodField()
    ticket_id = serializers.SerializerMethodField()
    reason = serializers.CharField(read_only=True)
    priority = serializers.CharField(read_only=True)
    status = serializers.CharField(read_only=True)
    assigned_to = serializers.SerializerMethodField()
    context_summary = serializers.CharField(read_only=True)
    history = serializers.JSONField(read_only=True)
    created_at = serializers.DateTimeField(read_only=True)
    updated_at = serializers.DateTimeField(read_only=True)
    resolved_at = serializers.DateTimeField(read_only=True)

    def get_conversation_id(self, obj):
        return str(obj.conversation.public_id)

    def get_ticket_id(self, obj):
        return _public_id(obj.ticket, obj.ticket_id)

    def get_assigned_to(self, obj):
        return _public_id(obj.assigned_to, obj.assigned_to_id)


class EscalationFilterSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=HumanEscalation.Status.choices, required=False)
    priority = serializers.ChoiceField(choices=HumanEscalation.Priority.choices, required=False)
    reason = serializers.ChoiceField(choices=HumanEscalation.Reason.choices, required=False)
    active = serializers.BooleanField(required=False)
    assigned = serializers.CharField(required=False)
    conversation_id = serializers.UUIDField(required=False)

    def validate_assigned(self, value):
        return parse_assigned_filter(value)


class EscalationCreateSerializer(serializers.Serializer):
    conversation_id = serializers.UUIDField()
    trigger = serializers.ChoiceField(choices=STAFF_TRIGGERS)
    priority = serializers.ChoiceField(choices=HumanEscalation.Priority.choices, required=False)
    note = serializers.CharField(max_length=NOTE_MAX_LENGTH, required=False, allow_blank=True)


class EscalationUpdateSerializer(serializers.Serializer):
    """Exactly one of assigned_to, priority or status; `note` rides along."""

    OPERATIONS = ("assigned_to", "priority", "status")

    assigned_to = serializers.UUIDField(required=False)
    priority = serializers.ChoiceField(choices=HumanEscalation.Priority.choices, required=False)
    status = serializers.ChoiceField(choices=STAFF_STATUS_MOVES, required=False)
    note = serializers.CharField(max_length=NOTE_MAX_LENGTH, required=False, allow_blank=True)

    def validate(self, attrs):
        if sum(name in attrs for name in self.OPERATIONS) != 1:
            raise serializers.ValidationError(
                "Send exactly one of assigned_to, priority or status."
            )
        return attrs


class ApprovalSerializer(serializers.Serializer):
    approval_id = serializers.UUIDField(source="public_id", read_only=True)
    conversation_id = serializers.SerializerMethodField()
    escalation_id = serializers.SerializerMethodField()
    tool_name = serializers.CharField(read_only=True)
    operation_summary = serializers.CharField(read_only=True)
    args_sha256 = serializers.CharField(read_only=True)
    status = serializers.CharField(read_only=True)
    expires_at = serializers.DateTimeField(read_only=True)
    decided_at = serializers.DateTimeField(read_only=True)
    decided_by = serializers.SerializerMethodField()
    decision_notes = serializers.CharField(read_only=True)
    created_at = serializers.DateTimeField(read_only=True)

    def get_conversation_id(self, obj):
        return str(obj.conversation.public_id)

    def get_escalation_id(self, obj):
        return _public_id(obj.escalation, obj.escalation_id)

    def get_decided_by(self, obj):
        return _public_id(obj.decided_by, obj.decided_by_id)


class ApprovalFilterSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=ApprovalRequest.Status.choices, required=False)
    conversation_id = serializers.UUIDField(required=False)
    escalation_id = serializers.UUIDField(required=False)


class ApprovalDecisionSerializer(serializers.Serializer):
    decision = serializers.ChoiceField(choices=("approved", "rejected"))
    decision_notes = serializers.CharField(
        max_length=NOTE_MAX_LENGTH, required=False, allow_blank=True
    )


# --- Internal agent sinks (Task 5.09) -------------------------------------------

_CORRELATION_ID = r"^[A-Za-z0-9_-]{1,64}$"
AGENT_TICKET_CATEGORIES = ("order", "product", "delivery", "returns", "billing", "other")
AGENT_TICKET_PRIORITIES = ("low", "normal", "high")  # never urgent: the model cannot self-escalate
AGENT_SUMMARY_MAX_LENGTH = 500


class StrictSerializer(serializers.Serializer):
    """Refuses fields it does not declare, so a signed caller cannot smuggle extras."""

    def to_internal_value(self, data):
        extra = set(data) - set(self.fields) if hasattr(data, "keys") else set()
        if extra:
            raise serializers.ValidationError({name: "Unknown field." for name in sorted(extra)})
        return super().to_internal_value(data)


class AgentTicketSerializer(StrictSerializer):
    organisation_id = serializers.UUIDField()
    conversation_id = serializers.UUIDField()
    category = serializers.ChoiceField(choices=AGENT_TICKET_CATEGORIES)
    priority = serializers.ChoiceField(choices=AGENT_TICKET_PRIORITIES, default="normal")
    summary = serializers.CharField(
        max_length=AGENT_SUMMARY_MAX_LENGTH, trim_whitespace=False, validators=[_nonblank]
    )
    correlation_id = serializers.RegexField(_CORRELATION_ID)


class AgentApprovalSerializer(StrictSerializer):
    organisation_id = serializers.UUIDField()
    conversation_id = serializers.UUIDField()
    tool_name = serializers.RegexField(r"^[a-z][a-z0-9_]{0,63}$")
    risk = serializers.ChoiceField(choices=("write", "destructive"))
    reason = serializers.ChoiceField(choices=("approval_required", "unsafe_operation"))
    correlation_id = serializers.RegexField(_CORRELATION_ID)
    call_id = serializers.RegexField(r"^[\x21-\x7E]{1,128}$")
    args_sha256 = serializers.RegexField(r"^[0-9a-f]{64}$")
