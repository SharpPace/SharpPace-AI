"""URL routes for the agent API (Task 5.05). Mounted under api/v1/ in app_settings/urls.py."""

from django.urls import path
from rest_framework.routers import SimpleRouter

from agents.views import AgentVersionListCreateView, AgentVersionPublishView, AgentViewSet

router = SimpleRouter()
router.register("agents", AgentViewSet, basename="agent")

urlpatterns = router.urls + [
    path(
        "agents/<uuid:public_id>/versions/",
        AgentVersionListCreateView.as_view(),
        name="agent-version-list",
    ),
    path(
        "agents/<uuid:public_id>/versions/<uuid:version_public_id>/publish/",
        AgentVersionPublishView.as_view(),
        name="agent-version-publish",
    ),
]
