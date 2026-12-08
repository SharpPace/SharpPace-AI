"""Views for the organisations API (Task 3.14)."""

from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect
from rest_framework import status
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


class OrganisationListView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "head", "options"]

    def get(self, request):
        memberships = (
            OrganisationMembership.objects.select_related("organisation")
            .filter(user=request.user)
            .order_by("organisation__name")
        )
        return Response(OrganisationMembershipSummarySerializer(memberships, many=True).data)


class SelectOrganisationView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated]
    http_method_names = ["post", "head", "options"]

    @method_decorator(csrf_protect)
    def post(self, request):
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
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, IsActiveMember]
    http_method_names = ["get", "head", "options"]

    def get(self, request):
        return Response(authorization.get_capability_document(request.membership))


class MemberListView(APIView):
    """List members of the active organisation, tenant-filtered AND scope-filtered."""

    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, require_permission("members.view")]
    http_method_names = ["get", "head", "options"]

    def get(self, request):
        members = (
            OrganisationMembership.objects.select_related("user")
            .filter(organisation=request.organisation)
            .order_by("-created_at")
        )
        members = authorization.filter_queryset_by_scope(
            membership=request.membership,
            permission_key="members.view",
            queryset=members,
        )
        return Response(MemberSerializer(members, many=True).data)


class InvitationCreateView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, require_permission("members.invite")]
    http_method_names = ["post", "head", "options"]

    @method_decorator(csrf_protect)
    def post(self, request):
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
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated]
    http_method_names = ["post", "head", "options"]

    @method_decorator(csrf_protect)
    def post(self, request):
        serializer = AcceptInvitationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        membership = accept_invitation(
            raw_token=serializer.validated_data["token"], user=request.user
        )
        return Response(
            OrganisationMembershipSummarySerializer(membership).data,
            status=status.HTTP_201_CREATED,
        )


class InvitationRevokeView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, require_permission("members.invite")]
    http_method_names = ["post", "head", "options"]

    @method_decorator(csrf_protect)
    def post(self, request, public_id):
        invitation = get_tenant_object_or_404(
            OrganisationInvitation.objects.all(), request.organisation, public_id=public_id
        )
        revoke_invitation(invitation=invitation, actor=request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)
