"""Signed internal integration lookup for the agent's tool validator (Task 8.09).

The agent asks per call whether the organisation has a connected integration. The answer
holds the connection id, type, status and non-secret config only. Credentials and the
credential reference never leave Django. Anything that is not a connected integration is
`available: false`, and an unknown organisation looks the same as an organisation with no
connection (no existence oracle).
"""

from rest_framework.response import Response

from core.internal_auth import InternalView
from integrations import services


class InternalResolveIntegrationView(InternalView):
    def get(self, request, organisation_public_id, integration_type):
        self._verify(request)
        return Response(services.resolve_integration(organisation_public_id, integration_type))
