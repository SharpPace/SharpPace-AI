"""Staff escalation and approval API views (Task 5.09).

Keys (owner decision 2026-12-11, existing catalogue keys): view = escalations.view;
create, assign and priority = escalations.assign; start, resolve, reopen and
approval decisions = escalations.resolve. Tenant scope and RBAC scope are applied
in `_scoped`; a row outside either is a 404.
"""

from rest_framework import status, viewsets
from rest_framework.authentication import SessionAuthentication
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from conversations import services as conversation_services
from core import authorization
from core.exceptions import DomainValidationError
from core.members import apply_assigned_filter, find_member
from core.permissions import ensure_permission, require_permission
from core.tenancy import get_tenant_object_or_404
from core.throttles import TENANT_WRITE_THROTTLES
from support import services
from support.models import ApprovalRequest, HumanEscalation
from support.serializers import (
    ApprovalDecisionSerializer,
    ApprovalFilterSerializer,
    ApprovalSerializer,
    EscalationCreateSerializer,
    EscalationFilterSerializer,
    EscalationSerializer,
    EscalationUpdateSerializer,
)
from support.workflows import ACTIVE_STATUSES

VIEW = "escalations.view"
ASSIGN = "escalations.assign"
RESOLVE = "escalations.resolve"


class _ScopedViewSet(viewsets.GenericViewSet):
    """Shared wiring: session auth, per-action keys, tenant + RBAC scoped lookups."""

    authentication_classes = [SessionAuthentication]
    throttle_classes = TENANT_WRITE_THROTTLES
    lookup_field = "public_id"
    action_keys = {}
    model = None
    select_related = ()

    def get_permissions(self):
        key = self.action_keys.get(self.action)
        return [IsAuthenticated(), require_permission(key)()] if key else [IsAuthenticated()]

    def _scoped(self, permission_key):
        rows = self.model.objects.filter(organisation=self.request.organisation).select_related(
            *self.select_related
        )
        return authorization.filter_queryset_by_scope(
            membership=self.request.membership, permission_key=permission_key, queryset=rows
        )

    def _get(self, public_id, permission_key):
        row = get_tenant_object_or_404(
            self._scoped(permission_key), self.request.organisation, public_id=public_id
        )
        self.check_object_permissions(self.request, row)
        return row


class EscalationViewSet(_ScopedViewSet):
    """Escalations of the active organisation (5.09)."""

    serializer_class = EscalationSerializer
    queryset = HumanEscalation.objects.none()
    model = HumanEscalation
    select_related = ("conversation", "ticket", "assigned_to")
    action_keys = {"list": VIEW, "retrieve": VIEW, "create": ASSIGN}

    def list(self, request):
        filters = EscalationFilterSerializer(data=request.query_params.dict())
        filters.is_valid(raise_exception=True)
        params = filters.validated_data
        rows = self._scoped(VIEW)
        for field in ("status", "priority", "reason"):
            if field in params:
                rows = rows.filter(**{field: params[field]})
        if "active" in params:
            active = rows.filter(status__in=ACTIVE_STATUSES)
            rows = active if params["active"] else rows.exclude(status__in=ACTIVE_STATUSES)
        if "conversation_id" in params:
            rows = rows.filter(conversation__public_id=params["conversation_id"])
        rows = apply_assigned_filter(rows, params.get("assigned"), request.membership)
        page = self.paginate_queryset(rows)
        return self.get_paginated_response(EscalationSerializer(page, many=True).data)

    def retrieve(self, request, public_id=None):
        return Response(EscalationSerializer(self._get(public_id, VIEW)).data)

    def create(self, request):
        serializer = EscalationCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        conversation = conversation_services.find_conversation(
            request.organisation, data["conversation_id"]
        )
        if conversation is None:
            raise DomainValidationError("Unknown conversation.")
        escalation, created = services.open_escalation(
            conversation,
            trigger=data["trigger"],
            priority=data.get("priority"),
            note=data.get("note", ""),
            actor=request.membership,
        )
        code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
        return Response(EscalationSerializer(escalation).data, status=code)

    def partial_update(self, request, public_id=None):
        serializer = EscalationUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        note = data.pop("note", "")
        operation, value = next(iter(data.items()))
        key = RESOLVE if operation == "status" else ASSIGN
        ensure_permission(request, key)
        escalation = self._get(public_id, key)
        ensure_permission(request, key, escalation)
        actor = request.membership
        if operation == "assigned_to":
            services.assign_escalation(
                escalation, assignee=find_member(request, value), actor=actor, note=note
            )
        elif operation == "priority":
            services.change_escalation_priority(escalation, priority=value, actor=actor)
        elif value == "in_progress":
            services.start_escalation(escalation, actor=actor, note=note)
        elif value == "resolved":
            services.resolve_escalation(escalation, actor=actor, note=note)
        else:
            services.reopen_escalation(escalation, actor=actor, note=note)
        return Response(EscalationSerializer(self._get(public_id, key)).data)


class ApprovalViewSet(_ScopedViewSet):
    """Approval requests of the active organisation; read-only except `decide` (5.09)."""

    serializer_class = ApprovalSerializer
    queryset = ApprovalRequest.objects.none()
    model = ApprovalRequest
    select_related = ("conversation", "escalation", "decided_by")
    action_keys = {"list": VIEW, "retrieve": VIEW, "decide": RESOLVE}

    def list(self, request):
        filters = ApprovalFilterSerializer(data=request.query_params.dict())
        filters.is_valid(raise_exception=True)
        params = filters.validated_data
        rows = self._scoped(VIEW)
        if "status" in params:
            rows = rows.filter(status=params["status"])
        if "conversation_id" in params:
            rows = rows.filter(conversation__public_id=params["conversation_id"])
        if "escalation_id" in params:
            rows = rows.filter(escalation__public_id=params["escalation_id"])
        page = self.paginate_queryset(rows)
        return self.get_paginated_response(ApprovalSerializer(page, many=True).data)

    def retrieve(self, request, public_id=None):
        return Response(ApprovalSerializer(self._get(public_id, VIEW)).data)

    @action(detail=True, methods=["post"])
    def decide(self, request, public_id=None):
        serializer = ApprovalDecisionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        approval = self._get(public_id, RESOLVE)
        services.decide_approval(
            approval,
            decision=serializer.validated_data["decision"],
            actor=request.membership,
            notes=serializer.validated_data.get("decision_notes", ""),
        )
        return Response(ApprovalSerializer(self._get(public_id, RESOLVE)).data)
