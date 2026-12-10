"""Role API views (Task 5.04). Views wire request, permission, serializer and service together."""

from rest_framework import status, viewsets
from rest_framework.authentication import SessionAuthentication
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from core import authorization
from core.permissions import require_permission
from core.tenancy import get_tenant_object_or_404
from core.throttles import TENANT_WRITE_THROTTLES
from permissions.models import TenantRole
from permissions.role_services import (
    create_custom_role,
    replace_role_permissions,
    update_custom_role,
)
from permissions.serializers import (
    RoleCreateSerializer,
    RolePermissionsSerializer,
    RoleSerializer,
    RoleUpdateSerializer,
)

ACTION_KEYS = {
    "list": "roles.view",
    "create": "roles.create",
    "partial_update": "roles.update",
    "set_permissions": "permissions.assign",
}
ACTION_PERMISSIONS = {name: require_permission(key) for name, key in ACTION_KEYS.items()}


class RoleViewSet(viewsets.GenericViewSet):
    """Tenant roles: list, create custom, update custom, set permissions (5.04)."""

    authentication_classes = [SessionAuthentication]
    throttle_classes = TENANT_WRITE_THROTTLES
    serializer_class = RoleSerializer
    lookup_field = "public_id"
    queryset = TenantRole.objects.none()

    def get_permissions(self):
        permission = ACTION_PERMISSIONS.get(self.action)
        return [IsAuthenticated(), permission()] if permission else [IsAuthenticated()]

    def get_queryset(self):
        roles = TenantRole.objects.filter(organisation=self.request.organisation).order_by(
            "role_key"
        )
        return authorization.filter_queryset_by_scope(
            membership=self.request.membership,
            permission_key=ACTION_KEYS.get(self.action, "roles.view"),
            queryset=roles,
        )

    def _get_role(self, public_id):
        role = get_tenant_object_or_404(
            self.get_queryset(), self.request.organisation, public_id=public_id
        )
        self.check_object_permissions(self.request, role)
        return role

    def list(self, request):
        page = self.paginate_queryset(self.get_queryset())
        return self.get_paginated_response(RoleSerializer(page, many=True).data)

    def create(self, request):
        serializer = RoleCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        role = create_custom_role(
            organisation=request.organisation,
            actor_membership=request.membership,
            **serializer.validated_data,
        )
        return Response(RoleSerializer(role).data, status=status.HTTP_201_CREATED)

    def partial_update(self, request, public_id=None):
        role = self._get_role(public_id)
        serializer = RoleUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        role = update_custom_role(
            role=role, actor_membership=request.membership, **serializer.validated_data
        )
        return Response(RoleSerializer(role).data)

    @action(detail=True, methods=["put"], url_path="permissions", url_name="permissions")
    def set_permissions(self, request, public_id=None):
        role = self._get_role(public_id)
        serializer = RolePermissionsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        role = replace_role_permissions(
            role=role,
            permission_keys=serializer.validated_data["permission_keys"],
            actor_membership=request.membership,
        )
        return Response(RoleSerializer(role).data)
