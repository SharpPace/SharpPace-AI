"""Read-only audit views (Task 5.11, O-4).

Authorization events need audit.view. Domain events need audit.view and, per entity type,
the view permission for that entity (C-5). An entity type not in the map is hidden.
"""

from rest_framework import generics
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import IsAuthenticated

from audit.models import AuthorizationAuditEvent, DomainAuditEvent
from audit.serializers import AuthorizationEventSerializer, DomainEventSerializer
from core import authorization
from core.permissions import require_permission

ENTITY_VIEW_PERMISSIONS = {"agent": "agents.view"}


class AuthorizationAuditEventListView(generics.ListAPIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, require_permission("audit.view")]
    serializer_class = AuthorizationEventSerializer

    def get_queryset(self):
        return (
            AuthorizationAuditEvent.objects.select_related("actor_membership")
            .filter(organisation=self.request.organisation)
            .order_by("-occurred_at")
        )


class DomainAuditEventListView(generics.ListAPIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, require_permission("audit.view")]
    serializer_class = DomainEventSerializer

    def get_queryset(self):
        visible_entities = [
            entity
            for entity, permission_key in ENTITY_VIEW_PERMISSIONS.items()
            if authorization.has_tenant_permission(
                membership=self.request.membership, permission_key=permission_key
            )
        ]
        return (
            DomainAuditEvent.objects.filter(
                organisation_id=self.request.organisation.id,
                entity_type__in=visible_entities,
            )
            .order_by("-occurred_at")
        )
