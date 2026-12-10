"""URL routes for the role API (Task 5.04). Mounted under api/v1/ in app_settings/urls.py."""

from rest_framework.routers import SimpleRouter

from permissions.views import RoleViewSet

router = SimpleRouter()
router.register("roles", RoleViewSet, basename="role")

urlpatterns = router.urls
