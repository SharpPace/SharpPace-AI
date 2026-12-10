"""Views for the organisations API (Tasks 3.14 and 5.02 to 5.03).

Resource lists are viewsets. One-purpose endpoints are APIViews, each with explicit
authentication, permissions and an extend_schema annotation. Views only wire request,
permission, serializer and service together (CLAUDE.md section 5a). Business rules
live in organisations/services.py, organisation_services.py, membership_services.py,
and permissions/services.py.
"""

from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.authentication import SessionAuthentication
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from core import authorization
from core.permissions import IsActiveMember, require_permission
from core.tenancy import get_tenant_object_or_404
from core.throttles import TENANT_WRITE_THROTTLES
from organisations.membership_services import reinstate_membership
from organisations.middleware import ACTIVE_ORG_SESSION_KEY
from organisations.models import Organisation, OrganisationInvitation, OrganisationMembership
from organisations.organisation_services import create_organisation, update_organisation
from organisations.serializers import (
    AcceptInvitationSerializer,
    InvitationCreateSerializer,
    InvitationSerializer,
    MemberRoleAssignSerializer,
    MemberSerializer,
    MemberStatusSerializer,
    OrganisationCreateSerializer,
    OrganisationDetailSerializer,
    OrganisationMembershipSummarySerializer,
    OrganisationUpdateSerializer,
    SelectOrganisationSerializer,
)
from organisations.services import (
    accept_invitation,
    create_invitation,
    is_protected_owner,
    revoke_invitation,
    revoke_membership,
    suspend_membership,
)

# Permission key per member action. Used for both the permission class and the scope filter.
MEMBER_ACTION_KEYS = {
    "list": "members.view",
    "retrieve": "members.view",
    "partial_update": "members.update",
    "suspend": "members.suspend",
    "remove": "members.remove",
}
MEMBER_ACTION_PERMISSIONS = {
    action_name: require_permission(key) for action_name, key in MEMBER_ACTION_KEYS.items()
}


class OrganisationMembershipViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    """The caller's organisation memberships (API2), and organisation creation (5.02).

    A plain JSON list, not a paginated envelope (D3).
    """

    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated]
    throttle_classes = TENANT_WRITE_THROTTLES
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

    @extend_schema(
        request=OrganisationCreateSerializer, responses={201: OrganisationDetailSerializer}
    )
    def create(self, request):
        """Create an organisation with the caller as its active owner (5.02)."""
        serializer = OrganisationCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        organisation, _membership = create_organisation(
            creator=request.user, **serializer.validated_data
        )
        return Response(
            OrganisationDetailSerializer(organisation).data, status=status.HTTP_201_CREATED
        )


class CurrentOrganisationView(APIView):
    """Retrieve or rename the active organisation (5.02). Rename needs active ownership (C-1)."""

    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, IsActiveMember]
    throttle_classes = TENANT_WRITE_THROTTLES
    http_method_names = ["get", "patch", "head", "options"]

    @extend_schema(request=None, responses={200: OrganisationDetailSerializer})
    def get(self, request):
        return Response(OrganisationDetailSerializer(request.organisation).data)

    @extend_schema(
        request=OrganisationUpdateSerializer, responses={200: OrganisationDetailSerializer}
    )
    def patch(self, request):
        serializer = OrganisationUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        organisation = update_organisation(
            organisation=request.organisation,
            actor_membership=request.membership,
            name=serializer.validated_data.get("name", request.organisation.name),
        )
        return Response(OrganisationDetailSerializer(organisation).data)


class MemberViewSet(viewsets.GenericViewSet):
    """Members of the active organisation (5.03). Tenant-filtered, then scope-filtered (API5).

    `list` returns a plain JSON array (D3). Other actions return one member or 204.
    """

    authentication_classes = [SessionAuthentication]
    throttle_classes = TENANT_WRITE_THROTTLES
    pagination_class = None
    serializer_class = MemberSerializer
    lookup_field = "public_id"
    queryset = OrganisationMembership.objects.none()

    def get_permissions(self):
        permission = MEMBER_ACTION_PERMISSIONS.get(self.action)
        return [IsAuthenticated(), permission()] if permission else [IsAuthenticated()]

    def get_queryset(self):
        members = (
            OrganisationMembership.objects.select_related("user")
            .filter(organisation=self.request.organisation)
            .order_by("-created_at")
        )
        return authorization.filter_queryset_by_scope(
            membership=self.request.membership,
            permission_key=MEMBER_ACTION_KEYS.get(self.action, "members.view"),
            queryset=members,
        )

    def _get_member(self, public_id):
        member = get_tenant_object_or_404(
            self.get_queryset(), self.request.organisation, public_id=public_id
        )
        self.check_object_permissions(self.request, member)
        return member

    def list(self, request):
        return Response(MemberSerializer(self.get_queryset(), many=True).data)

    def retrieve(self, request, public_id=None):
        return Response(MemberSerializer(self._get_member(public_id)).data)

    def partial_update(self, request, public_id=None):
        """Reinstate a suspended member (O-2). The only accepted status is `active`."""
        member = self._get_member(public_id)
        serializer = MemberStatusSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        member = reinstate_membership(
            organisation=request.organisation, membership=member, actor=request.user
        )
        return Response(MemberSerializer(member).data)

    @action(detail=True, methods=["post"])
    def suspend(self, request, public_id=None):
        member = self._get_member(public_id)
        suspend_membership(organisation=request.organisation, membership=member, actor=request.user)
        member.refresh_from_db()
        return Response(MemberSerializer(member).data)

    @action(detail=True, methods=["post"])
    def remove(self, request, public_id=None):
        member = self._get_member(public_id)
        revoke_membership(organisation=request.organisation, membership=member, actor=request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)


class MemberRoleAssignView(APIView):
    """Assign a tenant role to a member (5.04). Needs roles.assign."""

    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, require_permission("roles.assign")]
    throttle_classes = TENANT_WRITE_THROTTLES
    http_method_names = ["post", "head", "options"]

    @extend_schema(request=MemberRoleAssignSerializer, responses={201: OpenApiTypes.OBJECT})
    @method_decorator(csrf_protect)
    def post(self, request, public_id):
        member = get_tenant_object_or_404(
            OrganisationMembership.objects.select_related("user"),
            request.organisation,
            public_id=public_id,
        )
        serializer = MemberRoleAssignSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        role = get_tenant_object_or_404(
            authorization.tenant_roles_queryset(),
            request.organisation,
            public_id=serializer.validated_data["role_id"],
        )
        authorization.assign_role(
            membership=member,
            role=role,
            granted_by=request.membership,
            actor_is_owner=is_protected_owner(request.organisation, request.membership),
        )
        body = {"role_id": str(role.public_id), "role_key": role.role_key, "role_name": role.name}
        return Response(body, status=status.HTTP_201_CREATED)


class MemberRoleRevokeView(APIView):
    """Revoke a direct role assignment from a member (5.04). Needs roles.assign."""

    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, require_permission("roles.assign")]
    throttle_classes = TENANT_WRITE_THROTTLES
    http_method_names = ["post", "head", "options"]

    @extend_schema(request=None, responses={204: None})
    @method_decorator(csrf_protect)
    def post(self, request, public_id, role_public_id):
        member = get_tenant_object_or_404(
            OrganisationMembership.objects.select_related("user"),
            request.organisation,
            public_id=public_id,
        )
        role = get_tenant_object_or_404(
            authorization.tenant_roles_queryset(),
            request.organisation,
            public_id=role_public_id,
        )
        authorization.revoke_role(
            membership=member,
            role=role,
            actor=request.membership,
            actor_is_owner=is_protected_owner(request.organisation, request.membership),
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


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
    throttle_classes = TENANT_WRITE_THROTTLES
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
    throttle_classes = TENANT_WRITE_THROTTLES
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
    throttle_classes = TENANT_WRITE_THROTTLES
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
