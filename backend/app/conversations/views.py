"""Staff conversation API views (Task 5.07).

Views wire request, permission, serializer and service together. Tenant scope and
RBAC scope are applied in `_scoped`; a conversation outside either is a 404.
Permission keys follow the owner's decision of 2026-12-11 (existing catalogue keys).
"""

from django.db.models import F, Q
from rest_framework import status, viewsets
from rest_framework.authentication import SessionAuthentication
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from conversations import services
from conversations.models import Conversation
from conversations.serializers import (
    ConversationFilterSerializer,
    ConversationSerializer,
    ConversationUpdateSerializer,
    MessageSerializer,
    ReplySerializer,
    parse_idempotency_key,
)
from core import authorization
from core.exceptions import DomainConflictError
from core.members import apply_assigned_filter, find_member
from core.permissions import ensure_permission, require_permission
from core.tenancy import get_tenant_object_or_404
from core.throttles import TENANT_WRITE_THROTTLES
from support import services as support_services

VIEW = "conversations.view"
REPLY = "conversations.reply"
ASSIGN = "conversations.assign"
CLOSE = "conversations.close"

ACTION_KEYS = {"list": VIEW, "retrieve": VIEW}
ACTION_PERMISSIONS = {name: require_permission(key) for name, key in ACTION_KEYS.items()}
MESSAGE_PERMISSIONS = {"GET": require_permission(VIEW), "POST": require_permission(REPLY)}


class ConversationViewSet(viewsets.GenericViewSet):
    """Conversations of the active organisation for staff (5.07)."""

    authentication_classes = [SessionAuthentication]
    throttle_classes = TENANT_WRITE_THROTTLES
    serializer_class = ConversationSerializer
    lookup_field = "public_id"
    queryset = Conversation.objects.none()

    def get_permissions(self):
        if self.action == "messages":
            permission = MESSAGE_PERMISSIONS.get(self.request.method)
        else:
            permission = ACTION_PERMISSIONS.get(self.action)
        return [IsAuthenticated(), permission()] if permission else [IsAuthenticated()]

    def _scoped(self, permission_key):
        conversations = (
            Conversation.objects.filter(organisation=self.request.organisation)
            .select_related("customer", "assigned_to")
            .order_by(F("last_message_at").desc(nulls_last=True), "-created_at")
        )
        return authorization.filter_queryset_by_scope(
            membership=self.request.membership,
            permission_key=permission_key,
            queryset=conversations,
        )

    def _get_conversation(self, public_id, permission_key):
        return get_tenant_object_or_404(
            self._scoped(permission_key), self.request.organisation, public_id=public_id
        )

    def list(self, request):
        filters = ConversationFilterSerializer(data=request.query_params.dict())
        filters.is_valid(raise_exception=True)
        params = filters.validated_data
        queryset = self._scoped(VIEW)
        if "status" in params:
            queryset = queryset.filter(status=params["status"])
        if "handling_mode" in params:
            queryset = queryset.filter(handling_mode=params["handling_mode"])
        if "escalated" in params:
            with_staff = Q(status__in=("escalated", "human_active"))
            queryset = queryset.filter(with_staff if params["escalated"] else ~with_staff)
        queryset = apply_assigned_filter(queryset, params.get("assigned"), request.membership)
        page = self.paginate_queryset(queryset)
        return self.get_paginated_response(ConversationSerializer(page, many=True).data)

    def retrieve(self, request, public_id=None):
        return Response(ConversationSerializer(self._get_conversation(public_id, VIEW)).data)

    @action(detail=True, methods=["get", "post"], url_path="messages")
    def messages(self, request, public_id=None):
        if request.method == "POST":
            return self._reply(request, public_id)
        conversation = self._get_conversation(public_id, VIEW)
        queryset = conversation.messages.select_related("sender_membership").order_by(
            "sequence_number"
        )
        page = self.paginate_queryset(queryset)
        return self.get_paginated_response(MessageSerializer(page, many=True).data)

    def _reply(self, request, public_id):
        conversation = self._get_conversation(public_id, REPLY)
        key = parse_idempotency_key(request.headers.get("Idempotency-Key"))
        serializer = ReplySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        message, created = services.staff_reply(
            conversation,
            actor=request.membership,
            content=serializer.validated_data["content"],
            idempotency_key=key,
        )
        code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
        return Response(MessageSerializer(message).data, status=code)

    def partial_update(self, request, public_id=None):
        serializer = ConversationUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        operation, value = next(iter(serializer.validated_data.items()))
        key = self._permission_for(operation, value)
        ensure_permission(request, key)
        conversation = self._get_conversation(public_id, key)
        ensure_permission(request, key, conversation)
        self._apply(request, conversation, operation, value)
        return Response(ConversationSerializer(self._get_conversation(public_id, key)).data)

    @staticmethod
    def _permission_for(operation, value):
        if operation == "assigned_to":
            return ASSIGN
        if operation == "return_to_ai":
            return REPLY
        return CLOSE

    def _apply(self, request, conversation, operation, value):
        actor = request.membership
        if operation == "assigned_to":
            assignee = None if value is None else find_member(request, value)
            services.assign_conversation(conversation, assignee=assignee, actor=actor)
        elif operation == "return_to_ai":
            support_services.return_to_ai(conversation, actor=actor)
        elif value == "resolved":
            support_services.resolve_conversation_for_staff(conversation, actor=actor)
        elif value == "closed":
            # Staff close only a resolved conversation; inactivity closes are system actions.
            if conversation.status != "resolved":
                raise DomainConflictError("Only a resolved conversation can be closed.")
            services.close_conversation(conversation, actor=actor)
        else:
            services.reopen_conversation(conversation, to_status=value, actor=actor)
