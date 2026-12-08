"""User views (Tasks 2.02 to 2.08).

Public endpoints use session authentication (Task 2.01). Throttles follow L4 (login),
P3 (password endpoints and profile update), and V5 and V6 (email verification).
"""

from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
from drf_spectacular.utils import extend_schema
from rest_framework import generics, status
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from user.serializers import (
    AccountSerializer,
    LoginSerializer,
    PasswordChangeSerializer,
    PasswordResetConfirmSerializer,
    PasswordResetRequestSerializer,
    ProfileSerializer,
    ProfileUpdateSerializer,
    RegisterSerializer,
    VerifyEmailSerializer,
)
from user.services import (
    change_password,
    complete_password_reset,
    login_user,
    logout_user,
    register_user,
    request_password_reset,
    resend_verification_email,
    update_profile,
    verify_email,
)
from user.throttles import IpScopedRateThrottle, LoginRateThrottle


class CsrfView(APIView):
    """Issue the CSRF cookie the SPA needs before an anonymous POST (C1, D2, L6, P9, V6, K5)."""

    authentication_classes = [SessionAuthentication]
    permission_classes = [AllowAny]
    http_method_names = ["get", "head", "options"]

    @extend_schema(request=None, responses={204: None})
    @method_decorator(ensure_csrf_cookie)
    def get(self, request):
        """Return 204 and set the CSRF cookie. No body."""
        return Response(status=status.HTTP_204_NO_CONTENT)


class RegisterView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [AllowAny]

    @extend_schema(request=RegisterSerializer, responses={201: AccountSerializer})
    @method_decorator(csrf_protect)
    def post(self, request):
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = register_user(
            email=serializer.validated_data["email"],
            password=serializer.validated_data["password"],
        )
        return Response(AccountSerializer(user).data, status=status.HTTP_201_CREATED)


class LoginView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [AllowAny]
    # Keyed by IP on every request, so successful logins cannot reset the budget.
    throttle_classes = [LoginRateThrottle]
    throttle_scope = "login"

    @extend_schema(request=LoginSerializer, responses={200: AccountSerializer})
    @method_decorator(csrf_protect)
    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = login_user(
            request,
            email=serializer.validated_data["email"],
            password=serializer.validated_data["password"],
        )
        return Response(AccountSerializer(user).data, status=status.HTTP_200_OK)


class LogoutView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [AllowAny]

    # Decision K5: csrf_protect also covers anonymous requests, so a third-party
    # page cannot sign the user out. Authenticated requests are checked by DRF.
    @extend_schema(request=None, responses={204: None})
    @method_decorator(csrf_protect)
    def post(self, request):
        logout_user(request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class PasswordChangeView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated]
    # Authenticated requests are keyed by user id, so the limit applies per account (P3).
    # SessionAuthentication enforces CSRF for this endpoint (authenticated POST).
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "password_change"

    @extend_schema(request=PasswordChangeSerializer, responses={204: None})
    def post(self, request):
        serializer = PasswordChangeSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        change_password(
            request,
            current_password=serializer.validated_data["current_password"],
            new_password=serializer.validated_data["new_password"],
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class ProfileView(generics.RetrieveUpdateAPIView):
    """Read the signed-in profile (GET) or change its email (PATCH) (M1, M2, M4, A5, A7).

    PUT is not offered. A profile change always names the current password, so only
    a partial update is accepted. The email rules are in user/services.py (update_profile).
    """

    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated]
    serializer_class = ProfileSerializer
    http_method_names = ["get", "patch", "head", "options"]
    # Shares the password_change budget on purpose: both routes check the current password (P3).
    throttle_scope = "password_change"

    def get_throttles(self):
        """Limit the password check (PATCH) only. Reading the profile is not throttled."""
        if self.request.method == "PATCH":
            return [ScopedRateThrottle()]
        return []

    def get_object(self):
        """Return the signed-in account (M1)."""
        return self.request.user

    def update(self, request, *args, **kwargs):
        """Validate the input and call update_profile (M2). Partial updates only."""
        serializer = ProfileUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = update_profile(
            request.user,
            email=serializer.validated_data["email"],
            current_password=serializer.validated_data["current_password"],
        )
        return Response(ProfileSerializer(user).data, status=status.HTTP_200_OK)


class PasswordResetRequestView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [AllowAny]
    throttle_classes = [IpScopedRateThrottle]
    throttle_scope = "password_reset"

    @extend_schema(request=PasswordResetRequestSerializer, responses={202: None})
    @method_decorator(csrf_protect)
    def post(self, request):
        serializer = PasswordResetRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        # Same 202 whether, or not the account exists (P4).
        request_password_reset(email=serializer.validated_data["email"])
        return Response(status=status.HTTP_202_ACCEPTED)


class PasswordResetConfirmView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [AllowAny]
    throttle_classes = [IpScopedRateThrottle]
    throttle_scope = "password_reset_confirm"

    @extend_schema(request=PasswordResetConfirmSerializer, responses={204: None})
    @method_decorator(csrf_protect)
    def post(self, request):
        serializer = PasswordResetConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        complete_password_reset(
            serializer.validated_data["user"],
            new_password=serializer.validated_data["new_password"],
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class VerifyEmailView(APIView):
    """Confirm an address with the emailed link (V3, V6). Anonymous. Does not sign in."""

    authentication_classes = [SessionAuthentication]
    permission_classes = [AllowAny]
    throttle_classes = [IpScopedRateThrottle]
    throttle_scope = "email_verify"

    @extend_schema(request=VerifyEmailSerializer, responses={204: None})
    @method_decorator(csrf_protect)
    def post(self, request):
        serializer = VerifyEmailSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        verify_email(
            uid=serializer.validated_data["uid"],
            token=serializer.validated_data["token"],
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class ResendVerificationView(APIView):
    """Send a new verification link to the signed-in account (V5)."""

    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated]
    # Authenticated requests are keyed by user id, so the limit applies per account (V5).
    # SessionAuthentication enforces CSRF for this endpoint (authenticated POST).
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "email_verification_resend"

    @extend_schema(request=None, responses={202: None})
    def post(self, request):
        resend_verification_email(request.user)
        return Response(status=status.HTTP_202_ACCEPTED)
