"""URL routes for the `user` app (Tasks 2.02 to 2.08).

Included by app_settings/urls.py under `api/v1/`, so the full paths are
`/api/v1/auth/...`. Route names are unchanged.
"""

from django.urls import path

from user.views import (
    CsrfView,
    LoginView,
    LogoutView,
    PasswordChangeView,
    PasswordResetConfirmView,
    PasswordResetRequestView,
    ProfileView,
    RegisterView,
    ResendVerificationView,
    VerifyEmailView,
)

urlpatterns = [
    path("auth/csrf/", CsrfView.as_view(), name="auth-csrf"),
    path("auth/register/", RegisterView.as_view(), name="auth-register"),
    path("auth/login/", LoginView.as_view(), name="auth-login"),
    path("auth/logout/", LogoutView.as_view(), name="auth-logout"),
    path("auth/me/", ProfileView.as_view(), name="auth-me"),
    path("auth/password/change/", PasswordChangeView.as_view(), name="auth-password-change"),
    path(
        "auth/password/reset/",
        PasswordResetRequestView.as_view(),
        name="auth-password-reset",
    ),
    path(
        "auth/password/reset/confirm/",
        PasswordResetConfirmView.as_view(),
        name="auth-password-reset-confirm",
    ),
    path("auth/email/verify/", VerifyEmailView.as_view(), name="auth-email-verify"),
    path(
        "auth/email/verify/resend/",
        ResendVerificationView.as_view(),
        name="auth-email-verify-resend",
    ),
]
