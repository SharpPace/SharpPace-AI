"""URL routes for the `accounts` app (Task 2.09). Mounted under `api/v1/` in app_settings/urls.py."""

from django.urls import path

from accounts.views import GoogleSignInView

urlpatterns = [
    path("auth/google/", GoogleSignInView.as_view(), name="auth-google"),
]
