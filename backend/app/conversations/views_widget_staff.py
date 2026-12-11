"""Staff widget management API (Phase 9 completion), mounted at /api/v1/widget-configs/.

list and retrieve: `agents.view`; create, update and rotate-key: `agents.configure`.
Rows are tenant-scoped, so another organisation's widget is a 404. The widget key is a
public identifier (it ships in the shop's page), so showing it to staff is not a leak.
"""

from rest_framework import mixins, status, viewsets
from rest_framework.authentication import SessionAuthentication
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from agents import services as agent_services
from conversations import widget
from conversations.models import WidgetConfig
from conversations.widget_serializers import (
    WidgetConfigCreateSerializer,
    WidgetConfigSerializer,
    WidgetConfigUpdateSerializer,
)
from core.exceptions import DomainValidationError
from core.permissions import require_permission
from core.tenancy import get_tenant_object_or_404
from core.throttles import TENANT_WRITE_THROTTLES

VIEW = "agents.view"
CONFIGURE = "agents.configure"


class WidgetConfigViewSet(mixins.UpdateModelMixin, viewsets.GenericViewSet):
    authentication_classes = [SessionAuthentication]
    throttle_classes = TENANT_WRITE_THROTTLES
    serializer_class = WidgetConfigSerializer
    queryset = WidgetConfig.objects.none()
    lookup_field = "public_id"
    http_method_names = ["get", "post", "patch", "head", "options"]
    action_keys = {
        "list": VIEW,
        "retrieve": VIEW,
        "create": CONFIGURE,
        "partial_update": CONFIGURE,
        "rotate_key": CONFIGURE,
    }

    def get_permissions(self):
        key = self.action_keys.get(self.action)
        return [IsAuthenticated(), require_permission(key)()] if key else [IsAuthenticated()]

    def _rows(self):
        return WidgetConfig.objects.filter(organisation=self.request.organisation).select_related(
            "agent"
        )

    def _get(self, public_id):
        return get_tenant_object_or_404(
            self._rows(), self.request.organisation, public_id=public_id
        )

    def list(self, request):
        page = self.paginate_queryset(self._rows().order_by("-created_at"))
        return self.get_paginated_response(WidgetConfigSerializer(page, many=True).data)

    def retrieve(self, request, public_id=None):
        return Response(WidgetConfigSerializer(self._get(public_id)).data)

    def create(self, request):
        serializer = WidgetConfigCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        agent = agent_services.find_agent(request.organisation, data["agent_id"])
        if agent is None:
            raise DomainValidationError("Unknown agent.")
        config = widget.create_widget_config(
            agent, allowed_origins=data["allowed_origins"], actor=request.membership
        )
        return Response(WidgetConfigSerializer(config).data, status=status.HTTP_201_CREATED)

    def partial_update(self, request, public_id=None):
        serializer = WidgetConfigUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        config = self._get(public_id)
        if "allowed_origins" in data:
            widget.set_allowed_origins(config, data["allowed_origins"], actor=request.membership)
        if "is_active" in data and data["is_active"] != config.is_active:
            widget.set_active(config, data["is_active"], actor=request.membership)
        return Response(WidgetConfigSerializer(self._get(public_id)).data)

    @action(detail=True, methods=["post"], url_path="rotate-key")
    def rotate_key(self, request, public_id=None):
        config = widget.rotate_widget_key(self._get(public_id), actor=request.membership)
        return Response(WidgetConfigSerializer(config).data)
