"""Integration API routes (Task 5.10). Mounted under api/v1/ in app_settings/urls.py."""

from django.urls import path, re_path
from rest_framework.routers import SimpleRouter

from integrations.views import AvailableIntegrationsView, IntegrationConnectionViewSet
from integrations.views_internal import InternalResolveIntegrationView

router = SimpleRouter()
router.register(
    "integrations/connections", IntegrationConnectionViewSet, basename="integration-connection"
)

urlpatterns = [
    path(
        "integrations/available/", AvailableIntegrationsView.as_view(), name="integration-available"
    ),
    re_path(
        r"^integrations/internal/organisations/(?P<organisation_public_id>[0-9a-f-]{36})"
        r"/resolve/(?P<integration_type>[a-z][a-z0-9_]{1,39})/$",
        InternalResolveIntegrationView.as_view(),
        name="integration-internal-resolve",
    ),
    *router.urls,
]
