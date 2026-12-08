"""Root URL configuration.

Holds no route definitions. Each app owns its routes in its own urls.py.
API routes are mounted under `api/v1/` (Phase 0 spec, Part A).
"""

from django.urls import include, path

urlpatterns = [
    path("", include("core.urls")),
    path("api/v1/", include("user.urls")),
    path("api/v1/", include("accounts.urls")),
    path("api/v1/", include("organisations.urls")),
]
