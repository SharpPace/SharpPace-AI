"""Integration API views (Task 5.10). Views wire request, permission, serializer and service.

Rules are in integrations/services.py. Tenant scope comes from the active organisation on
the request (never from the body); another tenant's connection is a 404. Permissions:
view -> integrations.view, connect -> integrations.connect, validate and rotate ->
integrations.update, disconnect -> integrations.disconnect.
"""

from rest_framework import status, viewsets
from rest_framework.authentication import SessionAuthentication
from rest_framework.decorators import action
from rest_framework.generics import GenericAPIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from core.permissions import require_permission
from core.throttles import TENANT_WRITE_THROTTLES
from integrations import providers, services
from integrations.models import IntegrationConnection
from integrations.serializers import (
    AvailableIntegrationSerializer,
    ConnectSerializer,
    IntegrationConnectionSerializer,
    RotateCredentialsSerializer,
)

ACTION_KEYS = {
    "list": "integrations.view",
    "retrieve": "integrations.view",
    "create": "integrations.connect",
    "validate": "integrations.update",
    "rotate_credentials": "integrations.update",
    "disconnect": "integrations.disconnect",
}
ACTION_PERMISSIONS = {name: require_permission(key) for name, key in ACTION_KEYS.items()}
VIEW_PERMISSION = require_permission("integrations.view")


class AvailableIntegrationsView(GenericAPIView):
    """Integration types that can be connected (the registered providers)."""

    authentication_classes = [SessionAuthentication]
    serializer_class = AvailableIntegrationSerializer
    pagination_class = None

    def get_permissions(self):
        return [IsAuthenticated(), VIEW_PERMISSION()]

    def get(self, request):
        descriptions = [providers.describe(p) for p in providers.list_providers()]
        return Response({"results": AvailableIntegrationSerializer(descriptions, many=True).data})


class IntegrationConnectionViewSet(viewsets.GenericViewSet):
    """Integration connections of the active organisation."""

    authentication_classes = [SessionAuthentication]
    throttle_classes = TENANT_WRITE_THROTTLES
    serializer_class = IntegrationConnectionSerializer
    lookup_field = "public_id"
    queryset = IntegrationConnection.objects.none()

    def get_permissions(self):
        permission = ACTION_PERMISSIONS.get(self.action)
        return [IsAuthenticated(), permission()] if permission else [IsAuthenticated()]

    def get_queryset(self):
        include = self.request.query_params.get("include_disconnected", "").lower() == "true"
        return services.list_connections(self.request.organisation, include_disconnected=include)

    def _get_connection(self, public_id):
        connection = services.get_connection(self.request.organisation, public_id)
        self.check_object_permissions(self.request, connection)
        return connection

    def list(self, request):
        page = self.paginate_queryset(self.get_queryset())
        return self.get_paginated_response(IntegrationConnectionSerializer(page, many=True).data)

    def create(self, request):
        serializer = ConnectSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        connection = services.connect_integration(
            organisation=request.organisation,
            actor=request.user,
            actor_membership=request.membership,
            **serializer.validated_data,
        )
        return Response(
            IntegrationConnectionSerializer(connection).data, status=status.HTTP_201_CREATED
        )

    def retrieve(self, request, public_id=None):
        return Response(IntegrationConnectionSerializer(self._get_connection(public_id)).data)

    @action(detail=True, methods=["post"])
    def validate(self, request, public_id=None):
        connection = services.validate_connection(
            self._get_connection(public_id),
            actor=request.user,
            actor_membership=request.membership,
        )
        return Response(IntegrationConnectionSerializer(connection).data)

    @action(detail=True, methods=["post"], url_path="rotate-credentials")
    def rotate_credentials(self, request, public_id=None):
        connection = self._get_connection(public_id)
        serializer = RotateCredentialsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        connection = services.rotate_credentials(
            connection,
            actor=request.user,
            actor_membership=request.membership,
            **serializer.validated_data,
        )
        return Response(IntegrationConnectionSerializer(connection).data)

    @action(detail=True, methods=["post"])
    def disconnect(self, request, public_id=None):
        connection = services.disconnect_integration(
            self._get_connection(public_id),
            actor=request.user,
            actor_membership=request.membership,
        )
        return Response(IntegrationConnectionSerializer(connection).data)
