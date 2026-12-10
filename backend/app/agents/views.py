"""Agent API views (Task 5.05). Views wire request, permission, serializer and service together.

Lifecycle and version rules are in agents/services.py (4.02, 4.03). Tenant scope is
applied in get_queryset (Phase 3 scoping, CLAUDE.md section 6).
"""

from rest_framework import status, viewsets
from rest_framework.authentication import SessionAuthentication
from rest_framework.decorators import action
from rest_framework.generics import GenericAPIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from agents import services as agent_services
from agents.management_services import create_agent, update_agent
from agents.models import Agent, AgentVersion
from agents.serializers import (
    AgentCreateSerializer,
    AgentSerializer,
    AgentUpdateSerializer,
    AgentVersionCreateSerializer,
    AgentVersionSerializer,
)
from core import authorization
from core.permissions import require_permission
from core.tenancy import get_tenant_object_or_404
from core.throttles import TENANT_WRITE_THROTTLES

ACTION_KEYS = {
    "list": "agents.view",
    "retrieve": "agents.view",
    "create": "agents.create",
    "partial_update": "agents.configure",
    "pause": "agents.pause",
    "resume": "agents.pause",
    "archive": "agents.configure",
}
ACTION_PERMISSIONS = {name: require_permission(key) for name, key in ACTION_KEYS.items()}

VERSION_READ = require_permission("agents.view")
VERSION_WRITE = require_permission("agents.configure")
VERSION_PUBLISH = require_permission("agents.publish")


class AgentViewSet(viewsets.GenericViewSet):
    """Agents of the active organisation (5.05)."""

    authentication_classes = [SessionAuthentication]
    throttle_classes = TENANT_WRITE_THROTTLES
    serializer_class = AgentSerializer
    lookup_field = "public_id"
    queryset = Agent.objects.none()

    def get_permissions(self):
        permission = ACTION_PERMISSIONS.get(self.action)
        return [IsAuthenticated(), permission()] if permission else [IsAuthenticated()]

    def get_queryset(self):
        agents = Agent.objects.filter(organisation=self.request.organisation).order_by("name")
        return authorization.filter_queryset_by_scope(
            membership=self.request.membership,
            permission_key=ACTION_KEYS.get(self.action, "agents.view"),
            queryset=agents,
        )

    def _get_agent(self, public_id):
        agent = get_tenant_object_or_404(
            self.get_queryset(), self.request.organisation, public_id=public_id
        )
        self.check_object_permissions(self.request, agent)
        return agent

    def list(self, request):
        page = self.paginate_queryset(self.get_queryset())
        return self.get_paginated_response(AgentSerializer(page, many=True).data)

    def create(self, request):
        serializer = AgentCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        agent = create_agent(
            organisation=request.organisation,
            actor=request.user,
            actor_membership=request.membership,
            **serializer.validated_data,
        )
        return Response(AgentSerializer(agent).data, status=status.HTTP_201_CREATED)

    def retrieve(self, request, public_id=None):
        return Response(AgentSerializer(self._get_agent(public_id)).data)

    def partial_update(self, request, public_id=None):
        agent = self._get_agent(public_id)
        serializer = AgentUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        agent = update_agent(
            agent,
            actor=request.user,
            actor_membership=request.membership,
            **serializer.validated_data,
        )
        return Response(AgentSerializer(agent).data)

    @action(detail=True, methods=["post"])
    def pause(self, request, public_id=None):
        agent = agent_services.pause(
            self._get_agent(public_id), actor=request.user, actor_membership=request.membership
        )
        return Response(AgentSerializer(agent).data)

    @action(detail=True, methods=["post"])
    def resume(self, request, public_id=None):
        agent = agent_services.resume(
            self._get_agent(public_id), actor=request.user, actor_membership=request.membership
        )
        return Response(AgentSerializer(agent).data)

    @action(detail=True, methods=["post"])
    def archive(self, request, public_id=None):
        agent = agent_services.archive(
            self._get_agent(public_id), actor=request.user, actor_membership=request.membership
        )
        return Response(AgentSerializer(agent).data)


def _tenant_agent(request, public_id):
    """Tenant-scoped agent lookup for the version routes. Missing or foreign is 404."""
    return get_tenant_object_or_404(Agent.objects.all(), request.organisation, public_id=public_id)


class AgentVersionListCreateView(GenericAPIView):
    """List (agents.view) or create a draft version (agents.configure) for one agent (4.02)."""

    authentication_classes = [SessionAuthentication]
    throttle_classes = TENANT_WRITE_THROTTLES
    serializer_class = AgentVersionSerializer
    http_method_names = ["get", "post", "head", "options"]

    def get_permissions(self):
        permission = VERSION_READ if self.request.method == "GET" else VERSION_WRITE
        return [IsAuthenticated(), permission()]

    def get(self, request, public_id):
        agent = _tenant_agent(request, public_id)
        page = self.paginate_queryset(
            AgentVersion.objects.filter(agent=agent).order_by("-version_number")
        )
        return self.get_paginated_response(AgentVersionSerializer(page, many=True).data)

    def post(self, request, public_id):
        agent = _tenant_agent(request, public_id)
        serializer = AgentVersionCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        version = agent_services.create_draft_version(
            agent,
            configuration=serializer.validated_data["configuration"],
            created_by=request.user,
        )
        return Response(AgentVersionSerializer(version).data, status=status.HTTP_201_CREATED)


class AgentVersionPublishView(GenericAPIView):
    """Publish one version of one agent (4.03). Needs agents.publish."""

    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, VERSION_PUBLISH]
    throttle_classes = TENANT_WRITE_THROTTLES
    serializer_class = AgentSerializer
    http_method_names = ["post", "head", "options"]

    def post(self, request, public_id, version_public_id):
        agent = _tenant_agent(request, public_id)
        version = get_tenant_object_or_404(
            AgentVersion.objects.filter(agent=agent),
            request.organisation,
            public_id=version_public_id,
        )
        agent_services.publish_version(
            agent, version, actor=request.user, actor_membership=request.membership
        )
        agent.refresh_from_db()
        return Response(AgentSerializer(agent).data)
