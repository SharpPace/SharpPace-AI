"""Public widget API (Task 9.05), mounted under /api/v1/widget/.

No login and no staff session: a request is authorised by the widget key plus an
exact Origin match, and (after creation) a signed session token bound to one
conversation. Every refusal is the same 403 body, so nothing tells a caller whether
a key, an origin or a conversation exists.
"""

from django.conf import settings
from django.db import transaction
from django.http import HttpResponse
from django.utils.cache import patch_vary_headers
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from conversations import orchestration, services, widget
from conversations.models import Message
from conversations.widget_serializers import (
    StartConversationSerializer,
    customer_status,
    message_data,
    outcome_data,
)
from core.exceptions import DomainConflictError
from core.pagination import StandardPagination
from support import services as support_services

FORBIDDEN_BODY = {"detail": "Forbidden.", "code": "permission_denied"}
ALLOWED_HEADERS = "Content-Type, X-Widget-Key, X-Widget-Session, Idempotency-Key"
HUMAN_REQUEST_KEY = "x:request-human"


class _Refused(Exception):
    """Any authorisation failure; always rendered as the one FORBIDDEN_BODY."""


class WidgetView(APIView):
    authentication_classes = []
    permission_classes = []
    throttle_classes = []
    needs_session = True

    config = None
    conversation = None
    cors_origin = None

    # --- authorisation -------------------------------------------------------------

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if request.method == "OPTIONS":
            return
        origin = request.META.get("HTTP_ORIGIN")
        config = widget.resolve_config(request.META.get("HTTP_X_WIDGET_KEY"), origin)
        if config is None:
            raise _Refused
        self.config = config
        self.cors_origin = widget.normalise_origin(origin)
        if self.needs_session:
            self.conversation = widget.authorise_session(
                config, kwargs.get("conversation_id"), request.META.get("HTTP_X_WIDGET_SESSION")
            )
            if self.conversation is None:
                raise _Refused

    def handle_exception(self, exc):
        if isinstance(exc, _Refused):
            return Response(FORBIDDEN_BODY, status=status.HTTP_403_FORBIDDEN)
        if isinstance(exc, widget.RateLimited):
            response = Response(
                {"detail": "Too many requests.", "code": "rate_limited"},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )
            response["Retry-After"] = str(exc.retry_after)
            return response
        return super().handle_exception(exc)

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        if self.cors_origin:
            response["Access-Control-Allow-Origin"] = self.cors_origin
            patch_vary_headers(response, ["Origin"])
        return response

    def options(self, request, *args, **kwargs):
        origin = request.META.get("HTTP_ORIGIN")
        if not widget.origin_is_allowed_anywhere(origin):
            return Response(FORBIDDEN_BODY, status=status.HTTP_403_FORBIDDEN)
        response = HttpResponse(status=status.HTTP_204_NO_CONTENT)
        response["Access-Control-Allow-Origin"] = widget.normalise_origin(origin)
        response["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
        response["Access-Control-Allow-Headers"] = ALLOWED_HEADERS
        response["Access-Control-Max-Age"] = "600"
        patch_vary_headers(response, ["Origin"])
        return response

    # --- helpers ------------------------------------------------------------------------

    def limit_writes(self, request):
        """Count one write against the per-IP, per-session and per-organisation budgets."""
        widget.enforce_rate_limit("ip", widget.client_ip(request.META))
        if self.conversation is not None:
            widget.enforce_rate_limit("session", self.conversation.public_id)
        widget.enforce_rate_limit("org", self.config.organisation.public_id)

    def body(self, request):
        return request.data if isinstance(request.data, dict) else {}


class StartConversationView(WidgetView):
    needs_session = False

    def post(self, request):
        self.limit_writes(request)
        serializer = StartConversationSerializer(data=self.body(request))
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        conversation, visitor_token, session = widget.start_conversation(
            self.config,
            visitor_token=data.get("visitor_token"),
            display_name=data.get("display_name", ""),
            email=data.get("email", ""),
        )
        return Response(
            {
                "conversation_id": str(conversation.public_id),
                "session_token": session,
                "visitor_token": visitor_token,
                "expires_in": settings.WIDGET_SESSION_TTL_S,
            },
            status=status.HTTP_201_CREATED,
        )


class MessagesView(WidgetView):
    def get(self, request, conversation_id):
        queryset = Message.objects.filter(conversation=self.conversation).order_by(
            "sequence_number"
        )
        paginator = StandardPagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        return paginator.get_paginated_response([message_data(m) for m in page])

    def post(self, request, conversation_id):
        self.limit_writes(request)
        key = request.META.get("HTTP_IDEMPOTENCY_KEY")
        content = self.body(request).get("content")
        orchestration.validate_inputs(content, key)
        self._enforce_turn_cap(key)
        result = orchestration.process_customer_message(
            self.conversation, content=content, idempotency_key=key
        )
        self.conversation.refresh_from_db()
        return Response(
            outcome_data(self.conversation, result),
            status=status.HTTP_201_CREATED if result.created else status.HTTP_200_OK,
        )

    def _enforce_turn_cap(self, key):
        """Stop a runaway conversation; a replay of an accepted message is still served."""
        sent = Message.objects.filter(conversation=self.conversation, sender_type="customer")
        if sent.count() >= settings.WIDGET_MAX_TURNS and not sent.filter(idempotency_key=key):
            raise widget.RateLimited(settings.WIDGET_RATE_LIMITS["session"][1])


class ConfirmResolutionView(WidgetView):
    def post(self, request, conversation_id):
        self.limit_writes(request)
        conversation = self.conversation
        if conversation.status != "open_ai":
            raise DomainConflictError("This conversation can no longer be confirmed as resolved.")
        services.resolve_conversation(conversation, resolution_signal="customer_confirmed")
        return Response({"conversation_status": customer_status(conversation)})


class RequestHumanView(WidgetView):
    def post(self, request, conversation_id):
        self.limit_writes(request)
        conversation = self.conversation
        if conversation.status in ("resolved", "closed"):
            raise DomainConflictError("This conversation is finished.")
        replies = []
        if conversation.status == "open_ai":
            with transaction.atomic():
                _, created = support_services.open_escalation(
                    conversation, trigger="customer_request"
                )
                if created:
                    handover, _ = services.append_message(
                        conversation,
                        sender_type="system",
                        content=orchestration.HANDOVER_MESSAGE,
                        idempotency_key=HUMAN_REQUEST_KEY,
                    )
                    replies.append(handover)
        conversation.refresh_from_db()
        return Response(
            {
                "conversation_status": customer_status(conversation),
                "replies": [message_data(m) for m in replies],
            }
        )
