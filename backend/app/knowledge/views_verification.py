"""Domain verification views for website sources (Task 7.02b). Thin: request → permission → service → serializer."""

from __future__ import annotations

from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.generics import GenericAPIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from core.permissions import require_permission
from core.throttles import TENANT_WRITE_THROTTLES
from knowledge import verification
from knowledge.serializers import (
    DomainNameSerializer,
    DomainVerificationInstructionsSerializer,
    DomainVerificationSerializer,
)
from knowledge.views import _tenant_source


class SourceDomainVerificationView(GenericAPIView):
    """GET: status of every domain. POST: start (or reissue) the token for one domain."""

    authentication_classes = [SessionAuthentication]
    throttle_classes = TENANT_WRITE_THROTTLES
    http_method_names = ["get", "post", "head", "options"]

    def get_permissions(self):
        key = "knowledge.view" if self.request.method == "GET" else "knowledge.ingest"
        return [IsAuthenticated(), require_permission(key)()]

    def get(self, request, public_id):
        source = _tenant_source(request, public_id)
        rows = verification.list_domain_verifications(source=source)
        return Response(DomainVerificationSerializer(rows, many=True).data)

    def post(self, request, public_id):
        source = _tenant_source(request, public_id)
        serializer = DomainNameSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        row = verification.start_domain_verification(
            source=source,
            domain=serializer.validated_data["domain"],
            actor=request.user,
            actor_membership=request.membership,
        )
        return Response(
            DomainVerificationInstructionsSerializer(row).data,
            status=status.HTTP_201_CREATED,
        )


class SourceDomainVerificationCheckView(GenericAPIView):
    """POST: check the token file for one domain. Answers 200 with the result either way."""

    authentication_classes = [SessionAuthentication]
    throttle_classes = TENANT_WRITE_THROTTLES
    permission_classes = [IsAuthenticated, require_permission("knowledge.ingest")]
    http_method_names = ["post", "head", "options"]

    def post(self, request, public_id):
        source = _tenant_source(request, public_id)
        serializer = DomainNameSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        row = verification.check_domain_verification(
            source=source,
            domain=serializer.validated_data["domain"],
            actor=request.user,
            actor_membership=request.membership,
        )
        return Response(DomainVerificationSerializer(row).data)
