"""Root URL configuration."""

from django.conf import settings
from django.urls import path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from core.views import db_health, health
from user.views import LoginView, RegisterView

urlpatterns = [
    path("health/", health, name="health"),
    path("health/db/", db_health, name="health-db"),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/auth/register/", RegisterView.as_view(), name="auth-register"),
    path("api/auth/login/", LoginView.as_view(), name="auth-login"),
]

if settings.SWAGGER_ENABLED:
    urlpatterns += [
        path(
            "api/schema/swagger-ui/",
            SpectacularSwaggerView.as_view(url_name="schema"),
            name="swagger-ui",
        ),
    ]
