"""User views (Tasks 2.02 to 2.06).

Public endpoints use session authentication (Task 2.01). Throttles follow L4 (login),
P3 (password endpoints) and V5 and V6 (email verification).
"""

from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect
from rest_framework import status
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
    verify_email,
)
from user.throttles import IpScopedRateThrottle, LoginRateThrottle


class RegisterView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [AllowAny]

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

    def post(self, request):
        serializer = PasswordChangeSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        change_password(
            request,
            current_password=serializer.validated_data["current_password"],
            new_password=serializer.validated_data["new_password"],
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class PasswordResetRequestView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [AllowAny]
    throttle_classes = [IpScopedRateThrottle]
    throttle_scope = "password_reset"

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

    def post(self, request):
        resend_verification_email(request.user)
        return Response(status=status.HTTP_202_ACCEPTED)
