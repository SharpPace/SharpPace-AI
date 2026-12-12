"""Shared exception handling for the API (Tasks 1.02 and 1.07).

- Services raise DomainError subclasses. They do not import DRF or HTTP classes.
- custom_exception_handler maps each DomainError to one status and the body
  {"detail": <safe message>, "code": <stable code>}.
- DRF exceptions (authentication, serializer validation, Http404, PermissionDenied)
  keep DRF's own shapes.
- Unhandled exceptions return a generic HTTP 500 and are logged with traceback.

Configured through REST_FRAMEWORK["EXCEPTION_HANDLER"] in base settings.
"""

import logging

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler

from core.constants import SAFE_INTERNAL_ERROR_MESSAGE

logger = logging.getLogger(__name__)


class DomainError(Exception):
    """Business-rule failure raised by services. Maps to HTTP 400."""

    status_code = status.HTTP_400_BAD_REQUEST
    code = "bad_request"

    def __init__(self, message):
        super().__init__(message)


class DomainNotFoundError(DomainError):
    """Object missing, or belonging to another tenant. Maps to HTTP 404."""

    status_code = status.HTTP_404_NOT_FOUND
    code = "not_found"


class DomainConflictError(DomainError):
    """Unique clash or a state that blocks the action. Maps to HTTP 409."""

    status_code = status.HTTP_409_CONFLICT
    code = "conflict"


class DomainPermissionError(DomainError):
    """Caller is in the tenant but the role does not allow the action. Maps to HTTP 403."""

    status_code = status.HTTP_403_FORBIDDEN
    code = "permission_denied"


class DomainValidationError(DomainError):
    """Business validation that is not a serializer field error. Maps to HTTP 400."""

    status_code = status.HTTP_400_BAD_REQUEST
    code = "validation_error"


class DomainRateLimitError(DomainError):
    """A per-tenant budget is used up. Maps to HTTP 429."""

    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    code = "rate_limited"


class DomainServiceUnavailableError(DomainError):
    """A dependency such as the secret store is down. Maps to HTTP 503. The message is generic."""

    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    code = "service_unavailable"


def _domain_response(exc):
    """Return the standard body for a domain exception."""
    return Response({"detail": str(exc), "code": exc.code}, status=exc.status_code)


def custom_exception_handler(exc, context):
    """Map domain errors, then DRF errors, then fall back to a safe generic 500."""
    if isinstance(exc, DomainError):
        return _domain_response(exc)

    response = drf_exception_handler(exc, context)
    if response is not None:
        return response

    logger.error("Unhandled exception in API request", exc_info=exc)
    return Response(
        {"detail": SAFE_INTERNAL_ERROR_MESSAGE},
        status=status.HTTP_500_INTERNAL_SERVER_ERROR,
    )
