# Task 1.07 — Backend error handling (proposal)

Status: **AWAITING PROJECT-OWNER APPROVAL.** Tests are written and in the red state. The implementation below is not applied.

Branch: `task/1.07-backend-error-handling`, created from `task/1.06-app-module-structure`.

## 1. Scope

Roadmap Task 1.07 (`docs/engineering/Master-Development-Roadmap.md`, section "Task 1.07 — Backend error handling"):

- Domain exceptions.
- Validation errors.
- Authentication errors.
- Permission errors.
- Not-found errors.
- Conflict errors.
- Internal errors.
- Safe error responses.
- Logging behaviour.

## 2. Current state (inspected)

| Path | What it does today | Gap for 1.07 |
|---|---|---|
| `backend/app/core/exceptions.py` (Task 1.02) | `custom_exception_handler` wraps DRF's handler. Handled DRF exceptions keep `{"detail": ...}`. Unhandled exceptions return a generic 500 and are logged with traceback. | No domain exception type. Services would have to raise DRF classes (for example `Http404`, `PermissionDenied`), which ties business logic to HTTP. No conflict (409) at all. |
| `backend/app/core/constants.py` | `SAFE_INTERNAL_ERROR_MESSAGE` | None. Reused. |
| `backend/app/app_settings/settings/base.py` line 106 | `REST_FRAMEWORK["EXCEPTION_HANDLER"] = "core.exceptions.custom_exception_handler"` | None. Reused. |
| `backend/app/core/tests/test_shared_utilities.py` (Task 1.02) | 1.02 tests for the handler, 500 safety and logging | Kept passing. Not changed. |

So most of the safe-500 behaviour exists already from 1.02. 1.07 adds the domain layer and the 409 and 404 mapping, and records the response shape.

## 3. Sources consulted (CLAUDE.md section 8a)

| Source | What it says | Effect on this proposal |
|---|---|---|
| `amos-remote` → `AmosDrf` `amos-drf-overview.md` | Business logic lives in `services.py`. Views only route. Serializers validate. | **Adopted.** This is why services raise domain exceptions, not HTTP classes. |
| `amos-remote` → `AmosDrf` `amos-drf-response-envelope.md` | Error bodies in the OneUp variant are `{"ok": False, "error": "Readable sentence."}`. Serializer errors use DRF's field-error dict. | **Not adopted as the default.** The response envelope is an open project decision (CLAUDE.md section 3). Raised as recommendation R1. |
| `amos-remote` → `AmosDrf` `amos-drf-never.md` | Never business logic in a view. Never leave a view without explicit `permission_classes`. | **Adopted.** |
| Context7 → `/encode/django-rest-framework` (v3.15.2 docs, `api-guide/exceptions.md`, `settings.md`) | `APIException` subclasses set `status_code`, `default_detail`, `default_code`. `EXCEPTION_HANDLER` must return a `Response` or `None`; `None` becomes a 500. `handle_exception` handles `APIException`, Django `Http404` and `PermissionDenied`. | **Adopted.** The handler keeps returning `None` for unknown exceptions, so the generic 500 path stays. Domain exceptions are not `APIException` subclasses, so the handler maps them explicitly. |
| Context7 → DRF `APIException` example | Subclass with `status_code` and `default_code` | Considered for the domain layer, **rejected** for services because it puts HTTP into service code. Used only for the HTTP mapping. |
| Project: CLAUDE.md section 6 | Safe responses, no secrets in customer responses or logs. Tenant isolation. | **Adopted.** Tenant rule in section 4. |
| Project: `phase-00-spec.md` Part A | Services in `services.py`. Shared behaviour in one place. | **Adopted.** |

Recommendations raised, not applied:

- **R1 — Response envelope.** Amos OneUp uses `{"ok": false, "error": "..."}`. This proposal keeps DRF's `{"detail", "code"}`. Cost of switching later: every error body and every frontend error handler changes. Recommendation: decide with the Task 2.01 token and envelope decision (CLAUDE.md section 3), not now.
- **R2 — Authentication status code.** With `SessionAuthentication` (the current default), DRF returns **403** for an unauthenticated request, not 401, because that class has no `WWW-Authenticate` header. Phase 2 adds JWT, which returns 401. This proposal does not change the default. The test checks the handler's own mapping (401) and notes the stack-level 403 as known behaviour.

## 4. Design

### 4.1 Domain exceptions (services raise these)

`DomainError` is a plain Python `Exception`, not a DRF class. Each subclass sets an HTTP status and a stable code for the handler.

| Class | Status | Code | Used when |
|---|---|---|---|
| `DomainError` | 400 | `bad_request` | Base. Generic business-rule rejection. |
| `DomainNotFoundError` | 404 | `not_found` | Object missing, **or in another tenant** (never 403, so existence is not revealed). |
| `DomainConflictError` | 409 | `conflict` | Unique clash, state that blocks the action. |
| `DomainPermissionError` | 403 | `permission_denied` | Caller is authenticated and in the tenant, but the role does not allow the action. |
| `DomainValidationError` | 400 | `validation_error` | Business validation that is not a serializer field error. |

Authentication and serializer validation are **not** duplicated. They use DRF's `NotAuthenticated` (401 via the handler; see R2) and `ValidationError` (field-error dict), which the handler passes through unchanged.

### 4.2 Handler

`custom_exception_handler` checks for `DomainError` first. It returns `Response({"detail": str(exc), "code": exc.code}, status=exc.status_code)`. Every other exception goes to DRF's handler. If that returns `None`, the handler logs with traceback and returns the generic 500 from Task 1.02.

### 4.3 Safe messages

Domain messages are written by the service author and must be safe for customers. They must not contain SQL, paths, tokens or stack text. The handler does not add internals. A test checks that a generic `RuntimeError` text never reaches the body.

### 4.4 Logging

- 4xx (domain and DRF) are not logged as errors.
- Unhandled exceptions are logged at ERROR with traceback, as today.
- Redaction of sensitive fields in logs is Task 1.08, not this task.

## 5. Files (exact paths)

### 5.1 `backend/app/core/exceptions.py` (replaced)

Full proposed content:

```python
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
```

Note on `DomainError.__init__`: the message is required. A call with no message is a programming error and raises `TypeError`, which is correct.

### 5.2 `backend/app/core/tests/test_domain_exceptions.py` (new, already written)

Written and in the red state (ImportError: `DomainConflictError` not in `core.exceptions`). Full content is in that file.

No other file changes. No settings change: `EXCEPTION_HANDLER` already points at this module. No new dependency. No migration.

## 6. Database and security impact

- **Database:** none. No models, no migrations.
- **Security:**
  - Tenant isolation: a foreign-tenant object must raise `DomainNotFoundError` (404), never `DomainPermissionError`. This is enforced by the service, and the test documents it. The real cross-tenant tests come with the tenant model in Phase 3.
  - No internals in customer responses: the generic 500 and the domain body contain only the message and code.
  - Logs: 500 errors include traceback in the server log. This is existing 1.02 behaviour and is safe because the body is generic. Redaction of request data is Task 1.08.

## 7. Test mapping

| Requirement | Tests in `core/tests/test_domain_exceptions.py` |
|---|---|
| Domain exceptions defined and separate from HTTP | `test_domain_exceptions_do_not_depend_on_drf`, `test_domain_exceptions_subclass_domain_error`, `test_domain_error_carries_message_and_code` |
| Stable codes | `test_domain_exceptions_have_stable_codes` |
| Not-found errors (404) | `test_domain_not_found_maps_to_404_with_detail_and_code` |
| Conflict errors (409) | `test_domain_conflict_maps_to_409` |
| Permission errors (403) | `test_domain_permission_maps_to_403` |
| Validation errors (400) | `test_domain_validation_maps_to_400`, `test_drf_validation_error_keeps_field_error_dict` |
| Authentication errors (401 at handler) | `test_drf_authentication_error_is_kept_as_401` |
| Base domain error | `test_domain_error_base_class_maps_to_400` |
| Body shape is exactly detail and code | `test_domain_error_body_has_only_detail_and_code` |
| Tenant isolation rule | `test_tenant_isolation_uses_not_found_not_permission` |
| Internal errors stay generic | `test_unhandled_non_domain_exception_is_still_generic_500`, `test_runtime_error_through_stack_hides_internal_text` |
| Logging: 4xx not errors, 5xx errors | `test_domain_client_errors_are_not_logged_as_errors`, `test_unhandled_exception_is_logged_as_error` |
| Through the view stack | `test_domain_exception_through_stack_returns_mapped_json` (parametrised) |

Existing 1.02 tests in `test_shared_utilities.py` must still pass unchanged.

## 8. Test run (red state)

Command: `scripts/run-backend-tests.ps1 core/tests/test_domain_exceptions.py`
Result: collection error, `ImportError: cannot import name 'DomainConflictError' from 'core.exceptions'`. Expected red state. 0 tests ran.

Expected after approval and implementation: all tests in the file pass. Full-suite counts will be reported after the owner incorporates the code.

## 9. Open points for the owner

- **O1 — Response envelope (R1).** Keep `{"detail", "code"}` now, or adopt the Amos `ok`/`error` envelope? Recommendation: keep, decide with the envelope decision in CLAUDE.md section 3.
- **O2 — Unauthenticated status (R2).** Accept 403 from SessionAuthentication until Phase 2 JWT, or set a `WWW-Authenticate` header now? Recommendation: accept; no change in this task.
- **O3 — `DomainValidationError` vs serializer errors.** Recommendation: serializers keep field errors; `DomainValidationError` is only for cross-field business rules raised by services.

AWAITING PROJECT-OWNER APPROVAL — DO NOT IMPLEMENT DIRECTLY IN IDE.
