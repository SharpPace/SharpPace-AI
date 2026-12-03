# Task 1.02 — Shared backend utilities (proposal)

**Status:** Approved for manual incorporation (open questions resolved in section 10). DO NOT IMPLEMENT DIRECTLY IN IDE.
**Phase:** 1 — Django project foundation.
**Source of scope:** `docs/engineering/phases/phase-01-django-project-foundation/PHASE-01.md`, Task 1.02.
**Owner decision applied:** option 2 — plain DRF defaults for error bodies. No `ok` / `message` / `results` envelope (see `CLAUDE.md` §3).

## 1. Scope decisions

| Scope item (PHASE-01) | Decision in this proposal |
|---|---|
| Shared exception strategy | One shared `EXCEPTION_HANDLER` wrapping DRF's default handler (`core/exceptions.py`). |
| Standard API error structure | DRF default `{"detail": "..."}` for handled errors; field-error dict for validation. No envelope. |
| Common validation utilities | **Not created.** No Phase 1 field needs a shared validator yet, so this would be an abstraction without a use case. Added in the first task that needs one. Owner to confirm. |
| Shared constants | `core/constants.py`: page sizes and the safe internal-error message. |
| Common response conventions | DRF defaults (success = serializer data; error = `detail`). No module needed. |
| Reusable pagination conventions | One pagination class, `core/pagination.py`, set as the project default. |
| Common timestamp handling | Django `timezone.now()` with `USE_TZ = True` and `TIME_ZONE = "UTC"` (already in `base.py`). No wrapper module. Base model timestamps belong to Task 1.05. |

## 2. Amos alignment (AmosDrf, checked 2026-12-03)

- `amos-drf-response-envelope.md`: Amos uses an `ok` / `message` / `results` envelope. **Not adopted** (owner decision 2). Recorded as a deferred Amos pattern.
- `amos-drf-filtering-pagination.md`: Amos sets `pagination_class = PaginateItems` per view. We set one default class in `REST_FRAMEWORK`, which matches CLAUDE.md §5a ("one pagination class").
- Amos flags two drift bugs in its `PaginateItems` (`countItemsOnPage` and `totalPages` computed from `page_size`). We do **not** copy that code. Our class uses DRF's own `PageNumberPagination`.
- `amos-drf-workflow-tdd.md`: followed here (plan, red tests, then this proposal).

## 3. Library checks (Context7, DRF 3.18.3)

- `EXCEPTION_HANDLER` setting: a handler returns a `Response` or `None`. `None` makes Django return a plain HTTP 500, so the shared handler must return a `Response` for unhandled errors.
- `PageNumberPagination`: `page_size`, `page_size_query_param`, `max_page_size`. Invalid or non-positive `page_size` falls back to the default. Out-of-range pages raise `NotFound`.

## 4. Files

### 4.1 New: `backend/app/core/constants.py`

```python
"""Shared backend constants (Task 1.02).

Holds values used by more than one module. Keep this file small: a constant
belongs here only when two or more modules read it.
"""

DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 100

SAFE_INTERNAL_ERROR_MESSAGE = "An unexpected error occurred. This is not supposed to happen. Please try again later."
```

### 4.2 New: `backend/app/core/exceptions.py`

```python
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
```

### 4.3 New: `backend/app/core/pagination.py`

```python
"""Shared pagination conventions (Task 1.02).

Project default for every list endpoint. Views inherit it through
``REST_FRAMEWORK["DEFAULT_PAGINATION_CLASS"]``. Override only with a reason.
"""

from rest_framework.pagination import PageNumberPagination

from core.constants import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE


class StandardPagination(PageNumberPagination):
    page_size = DEFAULT_PAGE_SIZE
    page_size_query_param = "page_size"
    max_page_size = MAX_PAGE_SIZE
```

### 4.4 Changed: `backend/app/app_settings/settings/base.py` (full file)

Only the `REST_FRAMEWORK` block changes (two keys added). Everything else is unchanged from the current file.

```python
"""Base settings shared by every environment.

Holds no secrets and no environment-specific flags. Environment modules
(dev, test, prod) import this module and override only what they need.
"""

import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parents[2]  # backend/app


def env_str(name, default=None):
    value = os.environ.get(name, default)
    if value is None:
        raise ImproperlyConfigured(f"Required environment variable {name} is not set.")
    return value


def env_bool(name, default=False):
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def env_list(name, default=""):
    return [item.strip() for item in os.environ.get(name, default).split(",") if item.strip()]


SECRET_KEY = env_str("DJANGO_SECRET_KEY")
DEBUG = False
ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS")
SWAGGER_ENABLED = False

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "drf_spectacular",
    "core",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "app_settings.urls"
WSGI_APPLICATION = "app_settings.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ.get("POSTGRES_DB", "sharppace"),
        "USER": os.environ.get("POSTGRES_USER", "sharppace"),
        "PASSWORD": os.environ.get("POSTGRES_PASSWORD", ""),
        "HOST": os.environ.get("POSTGRES_HOST", "localhost"),
        "PORT": os.environ.get("POSTGRES_PORT", "5432"),
        "CONN_MAX_AGE": 60,
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-gb"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

REST_FRAMEWORK = {
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework.authentication.SessionAuthentication"],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "EXCEPTION_HANDLER": "core.exceptions.custom_exception_handler",
    "DEFAULT_PAGINATION_CLASS": "core.pagination.StandardPagination",
}

SPECTACULAR_SETTINGS = {
    "TITLE": "SharpPace API",
    "VERSION": "0.1.0",
}

LOG_LEVEL = os.environ.get("DJANGO_LOG_LEVEL", "INFO").upper()

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "standard": {"format": "%(asctime)s %(levelname)s %(name)s %(message)s"},
    },
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "standard"},
    },
    "root": {"handlers": ["console"], "level": LOG_LEVEL},
}
```

### 4.5 Test file (already written, not changed by this proposal)

`backend/app/core/tests/test_shared_utilities.py` — written in the IDE per CLAUDE.md §4 step 4.

## 5. Dependencies

None added. Uses the pinned `djangorestframework==3.18.3` and `Django==5.2.20`.

## 6. Database impact

None. No models and no migrations. The 500-path and pagination tests make no database queries.

## 7. Security impact

- **Information disclosure (reduced):** unhandled exceptions return only `SAFE_INTERNAL_ERROR_MESSAGE`. Exception text, class names, and tracebacks are not in the response body. Tested directly and through the URL stack.
- **Fail-closed:** unhandled errors always produce a response; none fall through to Django's default HTML 500 page.
- **Residual risk (logged, not returned):** the server-side log includes the traceback, and the exception message can contain sensitive text (for example a value passed into an error). Redaction of log content is Task 1.08 (sensitive-data redaction). Until then, code must not put secrets into exception messages.
- **Authentication and permissions:** unchanged. `DEFAULT_PERMISSION_CLASSES` stays `IsAuthenticated`; the new handler does not change which requests are allowed.
- **Pagination:** `max_page_size` caps `page_size` at 100, which limits unbounded result sets.

## 8. Test-mapping table

Test file: `backend/app/core/tests/test_shared_utilities.py`. Run from `backend/app/`: `pytest core/tests/test_shared_utilities.py`.

| Test | Covers | Expected to pass after incorporation because |
|---|---|---|
| `test_custom_exception_handler_is_configured_in_rest_framework_settings` | Shared exception strategy | `REST_FRAMEWORK["EXCEPTION_HANDLER"]` set in base.py |
| `test_handled_api_exception_keeps_drf_detail_shape_and_status` | Standard error structure | Handler delegates to DRF for handled exceptions |
| `test_permission_denied_returns_403_with_detail` | Standard error structure, permission errors | Same delegation |
| `test_validation_error_keeps_field_error_dict_and_400` | Standard error structure, validation | Same delegation |
| `test_unhandled_exception_returns_generic_500_not_none` | Internal errors | Handler returns a `Response` for unhandled exceptions |
| `test_unhandled_exception_body_is_safe_message_only` | Safe error responses (security) | Body is only `SAFE_INTERNAL_ERROR_MESSAGE` |
| `test_unhandled_exception_is_logged_with_traceback` | Logging behaviour | `logger.error(..., exc_info=exc)` |
| `test_handled_exception_is_not_logged_as_error` | Log levels | Handled path does not log |
| `test_unhandled_view_error_returns_json_500_through_the_stack` | Safe responses end to end (security) | Handler is used by DRF for real view errors |
| `test_not_found_view_error_returns_drf_detail_json_through_the_stack` | Standard error structure end to end | Handler delegates for `NotFound` |
| `test_safe_internal_error_message_is_generic` | Shared constants | Message contains no traceback or exception wording |
| `test_page_size_constants_are_sane` | Shared constants | `DEFAULT_PAGE_SIZE = 20`, `MAX_PAGE_SIZE = 100` |
| `test_pagination_class_is_the_project_default` | Pagination convention | `DEFAULT_PAGINATION_CLASS` set |
| `test_standard_pagination_uses_shared_constants` | Pagination convention | Class attributes read from constants |
| `test_paginate_returns_default_page_size_when_no_param` | Pagination | DRF default behaviour with `page_size = 20` |
| `test_paginate_clamps_page_size_to_max` | Pagination limits (security) | `max_page_size = 100` |
| `test_paginate_invalid_page_size_falls_back_to_default` (3 cases) | Pagination input handling | DRF falls back on `abc`, `0`, `-5` |
| `test_paginate_out_of_range_page_raises_not_found` | Pagination input handling | DRF raises `NotFound` |
| `test_paginated_response_has_standard_keys` | Response convention | DRF `count`, `next`, `previous`, `results` |

## 9. Expected failures before incorporation

- Collection error: `ModuleNotFoundError: No module named 'core.constants'` (current state, confirmed).
- After `core/constants.py` only: `core.exceptions` and `core.pagination` missing.
- Tests on settings (`EXCEPTION_HANDLER`, `DEFAULT_PAGINATION_CLASS`) fail until the base.py change is applied.
- `test_project_bootstrap.py` (29 tests) must still pass after incorporation.

## 10. Owner decisions (resolved)

1. **Confirmed:** common validation utilities and a timestamp wrapper are **not** created in 1.02 (see section 1).
2. **Confirmed, with changed wording:** `SAFE_INTERNAL_ERROR_MESSAGE` is `"An unexpected error occurred. This is not supposed to happen. Please try again later."` (section 4, `core/constants.py`).

Status: Approved for manual incorporation. The project owner incorporates the code in section 4 and then reruns the tests.
