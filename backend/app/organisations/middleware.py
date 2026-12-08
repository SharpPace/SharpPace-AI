"""Tenant resolution middleware (Task 3.10)."""

import uuid

from organisations.models import Organisation, OrganisationMembership

ORG_HEADER_META = "HTTP_X_ORGANISATION_ID"
ACTIVE_ORG_SESSION_KEY = "active_organisation_id"


class TenantResolutionMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.organisation = None
        request.membership = None
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated:
            membership = self._resolve_membership(request, user)
            if membership is not None:
                request.organisation = membership.organisation
                request.membership = membership
        return self.get_response(request)

    def _resolve_membership(self, request, user):
        base_qs = OrganisationMembership.objects.select_related("organisation").filter(
            user=user,
            status=OrganisationMembership.Status.ACTIVE,
            organisation__status=Organisation.Status.ACTIVE,
        )
        public_id = request.META.get(ORG_HEADER_META)
        if public_id:
            try:
                uuid.UUID(str(public_id))
            except (ValueError, TypeError):
                return None
            return base_qs.filter(organisation__public_id=public_id).first()

        session = getattr(request, "session", None)
        session_org_id = session.get(ACTIVE_ORG_SESSION_KEY) if session is not None else None
        if session_org_id:
            return base_qs.filter(organisation_id=session_org_id).first()
        return None
