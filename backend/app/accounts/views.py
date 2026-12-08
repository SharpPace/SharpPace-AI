"""Views for the `accounts` app (Task 2.09)."""

from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.serializers import GoogleSignInSerializer
from accounts.services import sign_in_with_google
from core.exceptions import DomainError
from user.serializers import AccountSerializer
from user.services import (
    GOOGLE_SIGN_IN_FAILURE,
    GOOGLE_SIGN_IN_SUCCESS,
    record_google_sign_in_event,
)
from user.throttles import LoginRateThrottle


class GoogleSignInView(APIView):
    """Sign in with a Google ID token (G1, G9). Anonymous. Every attempt is audited (G8)."""

    authentication_classes = [SessionAuthentication]
    permission_classes = [AllowAny]
    # Shares the login budget: token and password guesses count together (G9).
    throttle_classes = [LoginRateThrottle]
    throttle_scope = "login"
    http_method_names = ["post", "head", "options"]

    @extend_schema(request=GoogleSignInSerializer, responses={200: AccountSerializer})
    @method_decorator(csrf_protect)
    def post(self, request):
        """Verify the token, sign the account in, and audit the attempt."""
        serializer = GoogleSignInSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            user = sign_in_with_google(request, id_token=serializer.validated_data["id_token"])
        except DomainError as exc:
            record_google_sign_in_event(outcome=GOOGLE_SIGN_IN_FAILURE, reason=exc.code)
            raise
        record_google_sign_in_event(outcome=GOOGLE_SIGN_IN_SUCCESS, user=user)
        return Response(AccountSerializer(user).data, status=status.HTTP_200_OK)
