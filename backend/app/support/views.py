"""Staff ticket API views (Task 5.08). Views wire request, permission, serializer and service.

Tenant scope and RBAC scope are applied in `_scoped`; a ticket outside either is a 404.
Keys: support.view, support.create, support.update (owner decision 2026-12-11).
"""

from rest_framework import status, viewsets
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from conversations import services as conversation_services
from core import authorization
from core.exceptions import DomainValidationError
from core.members import apply_assigned_filter, find_member
from core.permissions import require_permission
from core.tenancy import get_tenant_object_or_404
from core.throttles import TENANT_WRITE_THROTTLES
from support import services
from support.models import SupportTicket
from support.serializers import (
    TicketCreateSerializer,
    TicketFilterSerializer,
    TicketSerializer,
    TicketUpdateSerializer,
)

VIEW = "support.view"
CREATE = "support.create"
UPDATE = "support.update"

ACTION_KEYS = {"list": VIEW, "retrieve": VIEW, "create": CREATE, "partial_update": UPDATE}
ACTION_PERMISSIONS = {name: require_permission(key) for name, key in ACTION_KEYS.items()}


class SupportTicketViewSet(viewsets.GenericViewSet):
    """Support tickets of the active organisation (5.08)."""

    authentication_classes = [SessionAuthentication]
    throttle_classes = TENANT_WRITE_THROTTLES
    serializer_class = TicketSerializer
    lookup_field = "public_id"
    queryset = SupportTicket.objects.none()

    def get_permissions(self):
        permission = ACTION_PERMISSIONS.get(self.action)
        return [IsAuthenticated(), permission()] if permission else [IsAuthenticated()]

    def _scoped(self, permission_key):
        tickets = SupportTicket.objects.filter(
            organisation=self.request.organisation
        ).select_related("customer", "assigned_to", "conversation")
        return authorization.filter_queryset_by_scope(
            membership=self.request.membership, permission_key=permission_key, queryset=tickets
        )

    def _get_ticket(self, public_id, permission_key):
        ticket = get_tenant_object_or_404(
            self._scoped(permission_key), self.request.organisation, public_id=public_id
        )
        self.check_object_permissions(self.request, ticket)
        return ticket

    def list(self, request):
        filters = TicketFilterSerializer(data=request.query_params.dict())
        filters.is_valid(raise_exception=True)
        params = filters.validated_data
        queryset = self._scoped(VIEW)
        for field in ("status", "priority", "source"):
            if field in params:
                queryset = queryset.filter(**{field: params[field]})
        if "conversation_id" in params:
            queryset = queryset.filter(conversation__public_id=params["conversation_id"])
        queryset = apply_assigned_filter(queryset, params.get("assigned"), request.membership)
        page = self.paginate_queryset(queryset)
        return self.get_paginated_response(TicketSerializer(page, many=True).data)

    def retrieve(self, request, public_id=None):
        return Response(TicketSerializer(self._get_ticket(public_id, VIEW)).data)

    def create(self, request):
        serializer = TicketCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        organisation = request.organisation
        conversation = self._reference(
            conversation_services.find_conversation, organisation, data.get("conversation_id")
        )
        customer = self._reference(
            conversation_services.find_customer, organisation, data.get("customer_id")
        )
        assignee = data.get("assigned_to")
        ticket = services.create_staff_ticket(
            organisation=organisation,
            actor=request.membership,
            summary=data["summary"],
            conversation=conversation,
            customer=customer,
            priority=data.get("priority", "normal"),
            category=data.get("category"),
            assigned_to=None if assignee is None else find_member(request, assignee),
        )
        return Response(TicketSerializer(ticket).data, status=status.HTTP_201_CREATED)

    @staticmethod
    def _reference(finder, organisation, public_id):
        """A tenant-scoped body reference; unknown or foreign ids are the same 400."""
        if public_id is None:
            return None
        found = finder(organisation, public_id)
        if found is None:
            raise DomainValidationError("Unknown reference.")
        return found

    def partial_update(self, request, public_id=None):
        ticket = self._get_ticket(public_id, UPDATE)
        serializer = TicketUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        changes = dict(serializer.validated_data)
        if "assigned_to" in changes and changes["assigned_to"] is not None:
            changes["assigned_to"] = find_member(request, changes["assigned_to"])
        services.update_ticket(ticket, actor=request.membership, **changes)
        return Response(TicketSerializer(self._get_ticket(public_id, UPDATE)).data)
