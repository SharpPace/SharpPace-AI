"""URL routes for the `core` app: health probes and the API schema.

Health routes stay unversioned (decision U2). The schema is versioned (U4).
"""

from django.conf import settings
from django.urls import path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from core.views import db_health, health

urlpatterns = [
    path("health/", health, name="health"),
    path("health/db/", db_health, name="health-db"),
    path("api/v1/schema/", SpectacularAPIView.as_view(), name="schema"),
]

if settings.SWAGGER_ENABLED:
    urlpatterns += [
        path(
            "api/v1/schema/swagger-ui/",
            SpectacularSwaggerView.as_view(url_name="schema"),
            name="swagger-ui",
        ),
    ]
