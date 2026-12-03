"""Task 1.02 — Shared backend utilities tests.

Written before the implementation (roadmap Phase 1, TDD rule). Expected to fail
at collection until the owner incorporates core/exceptions.py, core/pagination.py
and core/constants.py. See the Task 1.02 test plan in the conversation for the
case-to-behavior mapping.

Run from backend/app/:  pytest core/tests/test_shared_utilities.py
"""

import logging

import pytest
from django.conf import settings
from django.test import RequestFactory, override_settings
from django.urls import path
from rest_framework import status
from rest_framework.exceptions import (
    NotFound,
    PermissionDenied,
    ValidationError,
)
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from core.constants import (
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    SAFE_INTERNAL_ERROR_MESSAGE,
)
from core.exceptions import custom_exception_handler
from core.pagination import StandardPagination

pytestmark = [pytest.mark.unit]

SECRET_MARKER = "hunter2-super-secret"  # noqa: S105 - test-only sentinel, never a real credential


# --- Test-only views used to drive the exception handler through the stack --


class _RaisesUnhandled(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        raise RuntimeError(f"database password={SECRET_MARKER}")


class _RaisesNotFound(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        raise NotFound("Agent not found.")


urlpatterns = [
    path("boom/", _RaisesUnhandled.as_view(), name="test-boom"),
    path("missing/", _RaisesNotFound.as_view(), name="test-missing"),
]


# --- Shared exception strategy ---------------------------------------------


def test_custom_exception_handler_is_configured_in_rest_framework_settings():
    assert (
            settings.REST_FRAMEWORK.get("EXCEPTION_HANDLER")
            == "core.exceptions.custom_exception_handler"
    )


def test_handled_api_exception_keeps_drf_detail_shape_and_status():
    response = custom_exception_handler(NotFound("Agent not found."), {})
    assert response is not None
    assert response.status_code == status.HTTP_404_NOT_FOUND
    assert response.data == {"detail": "Agent not found."}


def test_permission_denied_returns_403_with_detail():
    response = custom_exception_handler(PermissionDenied("Not allowed."), {})
    assert response.status_code == status.HTTP_403_FORBIDDEN
    assert response.data == {"detail": "Not allowed."}


def test_validation_error_keeps_field_error_dict_and_400():
    exc = ValidationError({"email": ["Enter a valid email address."]})
    response = custom_exception_handler(exc, {})
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.data == {"email": ["Enter a valid email address."]}


def test_unhandled_exception_returns_generic_500_not_none():
    response = custom_exception_handler(RuntimeError("boom"), {})
    assert response is not None, "unhandled errors must not fall through to Django HTML"
    assert response.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR


def test_unhandled_exception_body_is_safe_message_only():
    response = custom_exception_handler(RuntimeError(f"password={SECRET_MARKER}"), {})
    assert response.data == {"detail": SAFE_INTERNAL_ERROR_MESSAGE}
    rendered = str(response.data)
    assert SECRET_MARKER not in rendered
    assert "RuntimeError" not in rendered
    assert "Traceback" not in rendered


def test_unhandled_exception_is_logged_with_traceback(caplog):
    with caplog.at_level(logging.ERROR, logger="core.exceptions"):
        custom_exception_handler(RuntimeError(f"password={SECRET_MARKER}"), {})
    records = [r for r in caplog.records if r.name == "core.exceptions"]
    assert records, "unhandled exceptions must be logged"
    assert records[0].exc_info is not None, "log record must carry the traceback"


def test_handled_exception_is_not_logged_as_error(caplog):
    with caplog.at_level(logging.ERROR, logger="core.exceptions"):
        custom_exception_handler(NotFound("Agent not found."), {})
    assert not [r for r in caplog.records if r.name == "core.exceptions"]


@override_settings(ROOT_URLCONF="core.tests.test_shared_utilities")
def test_unhandled_view_error_returns_json_500_through_the_stack(client):
    response = client.get("/boom/")
    assert response.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR
    assert "application/json" in response["Content-Type"]
    assert response.json() == {"detail": SAFE_INTERNAL_ERROR_MESSAGE}
    assert SECRET_MARKER not in response.content.decode()


@override_settings(ROOT_URLCONF="core.tests.test_shared_utilities")
def test_not_found_view_error_returns_drf_detail_json_through_the_stack(client):
    response = client.get("/missing/")
    assert response.status_code == status.HTTP_404_NOT_FOUND
    assert response.json() == {"detail": "Agent not found."}


# --- Shared constants ---------------------------------------------------------


def test_safe_internal_error_message_is_generic():
    assert isinstance(SAFE_INTERNAL_ERROR_MESSAGE, str)
    assert SAFE_INTERNAL_ERROR_MESSAGE.strip()
    lowered = SAFE_INTERNAL_ERROR_MESSAGE.lower()
    for leak in ("traceback", "exception", "error:", "django"):
        assert leak not in lowered


def test_page_size_constants_are_sane():
    assert DEFAULT_PAGE_SIZE == 20
    assert MAX_PAGE_SIZE == 100
    assert 0 < DEFAULT_PAGE_SIZE <= MAX_PAGE_SIZE


# --- Pagination conventions ---------------------------------------------------


def test_pagination_class_is_the_project_default():
    assert (
            settings.REST_FRAMEWORK.get("DEFAULT_PAGINATION_CLASS")
            == "core.pagination.StandardPagination"
    )


def test_standard_pagination_uses_shared_constants():
    assert StandardPagination.page_size == DEFAULT_PAGE_SIZE
    assert StandardPagination.max_page_size == MAX_PAGE_SIZE
    assert StandardPagination.page_size_query_param == "page_size"


def _request(query: str) -> Request:
    return Request(RequestFactory().get(f"/items/{query}"))


def test_paginate_returns_default_page_size_when_no_param():
    paginator = StandardPagination()
    page = paginator.paginate_queryset(list(range(100)), _request(""))
    assert len(page) == DEFAULT_PAGE_SIZE


def test_paginate_clamps_page_size_to_max():
    paginator = StandardPagination()
    page = paginator.paginate_queryset(list(range(500)), _request("?page_size=500"))
    assert len(page) == MAX_PAGE_SIZE


@pytest.mark.parametrize("query", ["?page_size=abc", "?page_size=0", "?page_size=-5"])
def test_paginate_invalid_page_size_falls_back_to_default(query):
    paginator = StandardPagination()
    page = paginator.paginate_queryset(list(range(100)), _request(query))
    assert len(page) == DEFAULT_PAGE_SIZE


def test_paginate_out_of_range_page_raises_not_found():
    paginator = StandardPagination()
    with pytest.raises(NotFound):
        paginator.paginate_queryset(list(range(5)), _request("?page=99"))


def test_paginated_response_has_standard_keys():
    paginator = StandardPagination()
    request = _request("")
    items = list(range(3))
    paginator.paginate_queryset(items, request)
    response = paginator.get_paginated_response(items)
    assert isinstance(response, Response)
    assert set(response.data.keys()) == {"count", "next", "previous", "results"}
    assert response.data["count"] == 3
    assert response.data["results"] == items
