"""Signed internal sinks for the customer-support agent (Task 5.09).

The agent calls these, never a browser. Every request is verified (HMAC over the
method, path, timestamp, nonce and body digest, with Redis nonce replay protection)
before anything is read. The organisation comes from the signed body; an unknown
organisation, an unknown conversation and another organisation's conversation are
the same 404, so the endpoints are no existence oracle.
"""

from rest_framework import status
from rest_framework.response import Response

from conversations import services as conversation_services
from core.exceptions import DomainNotFoundError
from core.internal_auth import InternalView
from support import services
from support.serializers import AgentApprovalSerializer, AgentTicketSerializer

APPROVAL_SUMMARY = "The AI agent asked to run {tool_name}, which needs a human decision."


def _conversation_or_404(data):
    conversation = conversation_services.find_conversation_in_organisation(
        data["organisation_id"], data["conversation_id"]
    )
    if conversation is None:
        raise DomainNotFoundError("Not found.")
    return conversation


def _created(created):
    return status.HTTP_201_CREATED if created else status.HTTP_200_OK


class InternalAgentTicketView(InternalView):
    """`create_support_ticket`: one open AI ticket per conversation, idempotent."""

    http_method_names = ["post", "options"]

    def post(self, request):
        self._verify(request)
        serializer = AgentTicketSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        conversation = _conversation_or_404(data)
        ticket, created = services.create_agent_ticket(
            conversation,
            category=data["category"],
            priority=data["priority"],
            summary=data["summary"],
            correlation_id=data["correlation_id"],
        )
        return Response(
            {
                "ticket_id": str(ticket.public_id),
                "organisation_id": str(data["organisation_id"]),
                "conversation_id": str(data["conversation_id"]),
                "status": ticket.status,
                "created": created,
            },
            status=_created(created),
        )


class InternalAgentApprovalView(InternalView):
    """A blocked write tool becomes a pending approval request and an escalation."""

    http_method_names = ["post", "options"]

    def post(self, request):
        self._verify(request)
        serializer = AgentApprovalSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        conversation = _conversation_or_404(data)
        approval, created = services.record_approval_request(
            conversation,
            tool_name=data["tool_name"],
            operation_summary=APPROVAL_SUMMARY.format(tool_name=data["tool_name"]),
            args_sha256=data["args_sha256"],
            root_execution_id=data["correlation_id"],
        )
        return Response(
            {
                "request_id": str(approval.public_id),
                "organisation_id": str(data["organisation_id"]),
                "status": approval.status,
            },
            status=_created(created),
        )
