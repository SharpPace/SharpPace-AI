"""URL routes for the organisations API (Task 3.14)."""

from django.urls import path

from organisations.views import (
    CapabilitiesView,
    InvitationAcceptView,
    InvitationCreateView,
    InvitationRevokeView,
    MemberListView,
    OrganisationListView,
    SelectOrganisationView,
)

urlpatterns = [
    path("organisations/", OrganisationListView.as_view(), name="organisation-list"),
    path("organisations/select/", SelectOrganisationView.as_view(), name="organisation-select"),
    path(
        "organisations/capabilities/",
        CapabilitiesView.as_view(),
        name="organisation-capabilities",
    ),
    path("organisations/members/", MemberListView.as_view(), name="organisation-members"),
    path("organisations/invitations/", InvitationCreateView.as_view(), name="invitation-create"),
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
]
