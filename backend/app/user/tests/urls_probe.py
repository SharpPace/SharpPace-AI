"""URL configuration for the Task 2.03 session tests.

Includes the real application routes and adds one protected probe endpoint.
The probe exists only in tests, so it can check idle and absolute session
expiry before any real protected endpoint exists (Task 2.08).
"""

from django.urls import include, path
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView


class WhoAmIProbe(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response({"email": request.user.email})


urlpatterns = [
    path("", include("app_settings.urls")),
    path("test-probe/whoami/", WhoAmIProbe.as_view(), name="test-probe-whoami"),
]
