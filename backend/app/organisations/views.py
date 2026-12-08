"""Views for the organisations API (Task 3.14, hybrid shape).

Resource lists are viewsets (organisation list and member list). One-purpose endpoints
are APIViews, each with explicit authentication, permissions and an extend_schema
annotation. Views only wire request, permission, serializer and service together.
Business rules live in organisations/services.py and permissions/services.py
(CLAUDE.md section 5a).
"""

from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from core import authorization
from core.permissions import IsActiveMember, require_permission
from core.tenancy import get_tenant_object_or_404
from organisations.middleware import ACTIVE_ORG_SESSION_KEY
from organisations.models import Organisation, OrganisationInvitation, OrganisationMembership
from organisations.serializers import (
    AcceptInvitationSerializer,
    InvitationCreateSerializer,
    InvitationSerializer,
    MemberSerializer,
    OrganisationMembershipSummarySerializer,
    SelectOrganisationSerializer,
)
from organisations.services import accept_invitation, create_invitation, revoke_invitation


class OrganisationMembershipViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    """The caller's organisation memberships (API2).

    A plain JSON list, not a paginated envelope (D3).
    """

    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated]
    pagination_class = None
    serializer_class = OrganisationMembershipSummarySerializer
    queryset = OrganisationMembership.objects.none()

    def get_queryset(self):
        """Return only the caller's memberships, with their organisations loaded."""
        return (
            OrganisationMembership.objects.select_related("organisation")
            .filter(user=self.request.user)
            .order_by("organisation__name")
        )


class MemberViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    """Members of the active organisation, tenant-filtered and then scope-filtered (API5).

    A plain JSON list, not a paginated envelope (D3).
    """

    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, require_permission("members.view")]
    pagination_class = None
    serializer_class = MemberSerializer
    queryset = OrganisationMembership.objects.none()

    def get_queryset(self):
        """Return the members of the active organisation that the caller's scope allows."""
        members = (
            OrganisationMembership.objects.select_related("user")
            .filter(organisation=self.request.organisation)
            .order_by("-created_at")
        )
        return authorization.filter_queryset_by_scope(
            membership=self.request.membership,
            permission_key="members.view",
            queryset=members,
        )


class SelectOrganisationView(APIView):
    """Set the active organisation in the session when the caller is an active member (API3)."""

    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated]
    http_method_names = ["post", "head", "options"]

    @extend_schema(request=SelectOrganisationSerializer, responses={200: OpenApiTypes.OBJECT})
    @method_decorator(csrf_protect)
    def post(self, request):
        """Return 200 with the capability document, or 404 for any ineligible target."""
        serializer = SelectOrganisationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        membership = (
            OrganisationMembership.objects.select_related("organisation")
            .filter(
                organisation__public_id=serializer.validated_data["organisation_id"],
                organisation__status=Organisation.Status.ACTIVE,
                user=request.user,
                status=OrganisationMembership.Status.ACTIVE,
            )
            .first()
        )
        if membership is None:
            return Response(
                {"detail": "Organisation not found.", "code": "not_found"},
                status=status.HTTP_404_NOT_FOUND,
            )
        request.session[ACTIVE_ORG_SESSION_KEY] = membership.organisation_id
        return Response(authorization.get_capability_document(membership))


class CapabilitiesView(APIView):
    """Return the caller's permission document for the active organisation (API4)."""

    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, IsActiveMember]
    http_method_names = ["get", "head", "options"]

    @extend_schema(request=None, responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        """Return the capability document for the request's active membership."""
        return Response(authorization.get_capability_document(request.membership))


class InvitationCreateView(APIView):
    """Create an invitation and return its raw token once (API6)."""

    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, require_permission("members.invite")]
    http_method_names = ["post", "head", "options"]

    @extend_schema(request=InvitationCreateSerializer, responses={201: InvitationSerializer})
    @method_decorator(csrf_protect)
    def post(self, request):
        """Return 201 with the invitation and the raw token, with no-store headers."""
        serializer = InvitationCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        invitation, raw_token = create_invitation(
            organisation=request.organisation,
            inviter=request.user,
            email=serializer.validated_data["email"],
        )
        body = InvitationSerializer(invitation).data
        body["token"] = raw_token  # returned once; never stored or logged
        response = Response(body, status=status.HTTP_201_CREATED)
        response["Cache-Control"] = "no-store"
        response["Pragma"] = "no-cache"
        return response


class InvitationAcceptView(APIView):
    """Accept an invitation with its token. Needs only a signed-in account (API6, S5)."""

    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated]
    http_method_names = ["post", "head", "options"]

    @extend_schema(
        request=AcceptInvitationSerializer,
        responses={201: OrganisationMembershipSummarySerializer},
    )
    @method_decorator(csrf_protect)
    def post(self, request):
        """Return 201 with the new active membership."""
        serializer = AcceptInvitationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        membership = accept_invitation(
            raw_token=serializer.validated_data["token"],
            user=request.user,
        )
        return Response(
            OrganisationMembershipSummarySerializer(membership).data,
            status=status.HTTP_201_CREATED,
        )


class InvitationRevokeView(APIView):
    """Revoke a pending invitation in the active organisation (API6, S6)."""

    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, require_permission("members.invite")]
    http_method_names = ["post", "head", "options"]

    @extend_schema(request=None, responses={204: None})
    @method_decorator(csrf_protect)
    def post(self, request, public_id):
        """Return 204. A foreign-tenant id and a missing id both return the same 404 (D6)."""
        invitation = get_tenant_object_or_404(
            OrganisationInvitation.objects.all(),
            request.organisation,
            public_id=public_id,
        )
        revoke_invitation(invitation=invitation, actor=request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)
