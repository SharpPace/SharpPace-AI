"""User services (Tasks 2.02 and 2.03).

Business rules for registration and sign-in. Views pass validated input only.
"""

from django.contrib.auth import authenticate, get_user_model, login
from django.utils import timezone
from rest_framework import status

from core.exceptions import DomainError
from user.models import normalize_email

SESSION_LOGIN_AT_KEY = "login_at"


class InvalidCredentialsError(DomainError):
    """Unknown email, wrong password, or inactive account. Maps to HTTP 400."""

    status_code = status.HTTP_400_BAD_REQUEST
    code = "invalid_credentials"

    def __init__(self):
        super().__init__("Invalid email or password.")


def register_user(*, email, password):
    """Create an active, unprivileged account with a hashed password.

    create_user forces is_staff and is_superuser to False and runs
    AUTH_PASSWORD_VALIDATORS again. Email is normalized by the model.
    """
    return get_user_model().objects.create_user(email=email, password=password)


def login_user(request, *, email, password):
    """Authenticate, cycle the session key, and record the login time.

    authenticate() returns None for an unknown email, a wrong password, or an
    inactive account. ModelBackend also hashes the password for unknown emails,
    so the timing is close for the two cases. All three raise the same error.
    """
    user = authenticate(request, username=normalize_email(email), password=password)
    if user is None:
        raise InvalidCredentialsError()
    login(request, user)
    request.session[SESSION_LOGIN_AT_KEY] = int(timezone.now().timestamp())
    return user
