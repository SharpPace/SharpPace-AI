"""Task 1.07 — Backend error handling tests.

Written before the implementation (CLAUDE.md section 4, step 4). Until
`core.exceptions` defines the domain exception classes below, the import fails
with ImportError. That is the expected red state.

Decisions these tests encode (proposal in
docs/engineering/proposals/task-1.07-proposal.md, awaiting project-owner approval):

- Services raise domain exceptions (`DomainError` and subclasses). These do not
  inherit from DRF, so business logic in services.py never imports HTTP classes.
- The shared exception handler maps each domain exception to one HTTP status and
  a body of exactly {"detail": <safe message>, "code": <stable code>}.
- Tenant isolation: a missing object and an object in another tenant both map to
  NotFound (404), never Forbidden (403), so a caller cannot probe for existence.
- Authentication and validation reuse DRF's NotAuthenticated and ValidationError.
  They are not duplicated.
- Unhandled exceptions stay generic HTTP 500 (existing behaviour from Task 1.02).
- 4xx domain errors are not logged as errors. Only 5xx errors are.

Host-side run (from the repo root):  scripts/run-backend-tests.ps1 core/tests/test_domain_exceptions.py
"""

import logging

import pytest
from django.test import RequestFactory
from django.urls import path
from rest_framework import status
from rest_framework.exceptions import APIException, NotAuthenticated, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.views import APIView

from core.constants import SAFE_INTERNAL_ERROR_MESSAGE
from core.exceptions import (
    DomainConflictError,
    DomainError,
    DomainNotFoundError,
    DomainPermissionError,
    DomainValidationError,
    custom_exception_handler,
)


class _Raises(APIView):
    """Test view that raises a given exception class in GET."""

    authentication_classes = []
    permission_classes = [AllowAny]
    exc_class = DomainError

    def get(self, request):
        raise self.exc_class("Test message.")


class _RaisesNotFound(_Raises):
    exc_class = DomainNotFoundError


class _RaisesConflict(_Raises):
    exc_class = DomainConflictError


class _RaisesPermission(_Raises):
    exc_class = DomainPermissionError


class _RaisesValidation(_Raises):
    exc_class = DomainValidationError


class _RaisesRuntime(_Raises):
    def get(self, request):
        raise RuntimeError("database password is hunter2")


urlpatterns = [
    path("domain/not-found/", _RaisesNotFound.as_view(), name="t-not-found"),
    path("domain/conflict/", _RaisesConflict.as_view(), name="t-conflict"),
    path("domain/permission/", _RaisesPermission.as_view(), name="t-permission"),
    path("domain/validation/", _RaisesValidation.as_view(), name="t-validation"),
    path("domain/runtime/", _RaisesRuntime.as_view(), name="t-runtime"),
]


# --- Structure (unit) -------------------------------------------------------


@pytest.mark.unit
@pytest.mark.parametrize(
    "exc_class",
    [
        DomainError,
        DomainNotFoundError,
        DomainConflictError,
        DomainPermissionError,
        DomainValidationError,
    ],
)
def test_domain_exceptions_do_not_depend_on_drf(exc_class):
    # Services must stay free of HTTP classes.
    assert not issubclass(exc_class, APIException)


@pytest.mark.unit
@pytest.mark.parametrize(
    "exc_class",
    [DomainNotFoundError, DomainConflictError, DomainPermissionError, DomainValidationError],
)
def test_domain_exceptions_subclass_domain_error(exc_class):
    assert issubclass(exc_class, DomainError)


@pytest.mark.unit
def test_domain_exceptions_have_stable_codes():
    assert DomainNotFoundError.code == "not_found"
    assert DomainConflictError.code == "conflict"
    assert DomainPermissionError.code == "permission_denied"
    assert DomainValidationError.code == "validation_error"


@pytest.mark.unit
def test_domain_error_carries_message_and_code():
    exc = DomainConflictError("Email already in use.")
    assert str(exc) == "Email already in use."
    assert exc.code == "conflict"


# --- Handler mapping (unit) -------------------------------------------------


def _handle(exc):
    return custom_exception_handler(exc, {})


@pytest.mark.unit
def test_domain_not_found_maps_to_404_with_detail_and_code():
    response = _handle(DomainNotFoundError("Agent not found."))
    assert response.status_code == status.HTTP_404_NOT_FOUND
    assert response.data == {"detail": "Agent not found.", "code": "not_found"}


@pytest.mark.unit
def test_domain_conflict_maps_to_409():
    response = _handle(DomainConflictError("Email already in use."))
    assert response.status_code == status.HTTP_409_CONFLICT
    assert response.data == {"detail": "Email already in use.", "code": "conflict"}


@pytest.mark.unit
def test_domain_permission_maps_to_403():
    response = _handle(DomainPermissionError("You cannot change this agent."))
    assert response.status_code == status.HTTP_403_FORBIDDEN
    assert response.data == {
        "detail": "You cannot change this agent.",
        "code": "permission_denied",
    }


@pytest.mark.unit
def test_domain_validation_maps_to_400():
    response = _handle(DomainValidationError("Name must not be blank."))
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.data == {
        "detail": "Name must not be blank.",
        "code": "validation_error",
    }


@pytest.mark.unit
def test_drf_authentication_error_is_kept_as_401():
    response = _handle(NotAuthenticated())
    assert response.status_code == status.HTTP_401_UNAUTHORIZED
    assert "detail" in response.data


@pytest.mark.unit
def test_drf_validation_error_keeps_field_error_dict():
    response = _handle(ValidationError({"email": ["Enter a valid email address."]}))
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.data == {"email": ["Enter a valid email address."]}


@pytest.mark.unit
def test_domain_error_body_has_only_detail_and_code():
    response = _handle(DomainConflictError("Conflict."))
    assert set(response.data) == {"detail", "code"}


@pytest.mark.unit
def test_unhandled_non_domain_exception_is_still_generic_500():
    response = _handle(RuntimeError("secret internals"))
    assert response.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR
    assert response.data == {"detail": SAFE_INTERNAL_ERROR_MESSAGE}
    assert "secret internals" not in str(response.data)


@pytest.mark.unit
def test_domain_error_base_class_maps_to_400():
    # The base class is a generic business-rule failure.
    response = _handle(DomainError("Something was rejected."))
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.data["code"] == "bad_request"


@pytest.mark.unit
def test_tenant_isolation_uses_not_found_not_permission():
    # Documents the rule: a foreign-tenant object is reported as not found.
    # The service is responsible for raising DomainNotFoundError in that case.
    assert issubclass(DomainNotFoundError, DomainError)
    assert not issubclass(DomainNotFoundError, DomainPermissionError)


# --- Logging (unit) ---------------------------------------------------------


@pytest.mark.unit
def test_domain_client_errors_are_not_logged_as_errors(caplog):
    with caplog.at_level(logging.ERROR, logger="core.exceptions"):
        _handle(DomainConflictError("Conflict."))
    assert not [r for r in caplog.records if r.levelno >= logging.ERROR]


@pytest.mark.unit
def test_unhandled_exception_is_logged_as_error(caplog):
    with caplog.at_level(logging.ERROR, logger="core.exceptions"):
        _handle(RuntimeError("boom"))
    assert any(r.levelno == logging.ERROR for r in caplog.records)


# --- Through the view stack (django_db not needed) --------------------------


@pytest.fixture
def domain_urls(settings):
    settings.ROOT_URLCONF = __name__
    return settings


@pytest.mark.unit
@pytest.mark.parametrize(
    ("url", "expected_status", "expected_code"),
    [
        ("/domain/not-found/", 404, "not_found"),
        ("/domain/conflict/", 409, "conflict"),
        ("/domain/permission/", 403, "permission_denied"),
        ("/domain/validation/", 400, "validation_error"),
    ],
)
def test_domain_exception_through_stack_returns_mapped_json(
    domain_urls, client, url, expected_status, expected_code
):
    response = client.get(url)
    assert response.status_code == expected_status
    assert response.json() == {"detail": "Test message.", "code": expected_code}


@pytest.mark.unit
def test_runtime_error_through_stack_hides_internal_text(domain_urls, client):
    response = client.get("/domain/runtime/")
    assert response.status_code == 500
    body = response.json()
    assert body == {"detail": SAFE_INTERNAL_ERROR_MESSAGE}
    assert "hunter2" not in response.content.decode()


@pytest.mark.unit
def test_request_factory_is_usable_for_direct_view_calls():
    # Sanity check for the view used above, independent of URL routing.
    request = RequestFactory().get("/domain/conflict/")
    response = _RaisesConflict.as_view()(request)
    response.render()
    assert response.status_code == 409
