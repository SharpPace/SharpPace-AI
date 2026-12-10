"""URL routes for the organisations API (Tasks 3.14 and 5.02 to 5.04).

Resource lists are viewsets registered on a SimpleRouter (D1). One-purpose endpoints are
plain paths with explicit names, placed beside the router (Amos DRF urls-routing).
"""

from django.urls import path
from rest_framework.routers import SimpleRouter

from organisations.views import (
    CapabilitiesView,
    CurrentOrganisationView,
    InvitationAcceptView,
    InvitationCreateView,
    InvitationRevokeView,
    MemberRoleAssignView,
    MemberRoleRevokeView,
    MemberViewSet,
    OrganisationMembershipViewSet,
    SelectOrganisationView,
)

router = SimpleRouter()
router.register("organisations", OrganisationMembershipViewSet, basename="organisation")
router.register("organisations/members", MemberViewSet, basename="organisation-member")

urlpatterns = router.urls + [
    path("organisations/select/", SelectOrganisationView.as_view(), name="organisation-select"),
    path(
        "organisations/capabilities/",
        CapabilitiesView.as_view(),
        name="organisation-capabilities",
    ),
    path("organisations/current/", CurrentOrganisationView.as_view(), name="organisation-current"),
    path(
        "organisations/invitations/",
        InvitationCreateView.as_view(),
        name="invitation-create",
    ),
    path(
        "organisations/invitations/accept/",
        InvitationAcceptView.as_view(),
        name="invitation-accept",
    ),
    path(
        "organisations/invitations/<uuid:public_id>/revoke/",
        InvitationRevokeView.as_view(),
        name="invitation-revoke",
    ),
    path(
        "organisations/members/<uuid:public_id>/roles/",
        MemberRoleAssignView.as_view(),
        name="member-role-assign",
    ),
    path(
        "organisations/members/<uuid:public_id>/roles/<uuid:role_public_id>/revoke/",
        MemberRoleRevokeView.as_view(),
        name="member-role-revoke",
    ),
]
