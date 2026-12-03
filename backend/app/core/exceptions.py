"""Shared exception handling for the Django REST Framework API (Task 1.02).

Wraps DRF's default handler so that:
- handled DRF exceptions keep the standard ``{"detail": ...}`` body and status;
- unhandled exceptions return a generic HTTP 500 JSON body, never the exception
  text or a traceback, and are logged server-side with their traceback.

Configured through ``REST_FRAMEWORK["EXCEPTION_HANDLER"]`` in base settings.
"""

import logging

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler

from core.constants import SAFE_INTERNAL_ERROR_MESSAGE

logger = logging.getLogger(__name__)


def custom_exception_handler(exc, context):
    response = drf_exception_handler(exc, context)
    if response is not None:
        return response

    logger.error("Unhandled exception in API request", exc_info=exc)
    return Response(
        {"detail": SAFE_INTERNAL_ERROR_MESSAGE},
        status=status.HTTP_500_INTERNAL_SERVER_ERROR,
    )
