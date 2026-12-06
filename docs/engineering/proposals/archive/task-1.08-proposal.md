# Task 1.08 — Logging and observability foundation (proposal)

Status: **AWAITING PROJECT-OWNER APPROVAL.** Tests are written and in the red state. The implementation below is not applied.

Branch: `task/1.08-logging-observability`, created from `task/1.07-backend-error-handling`. Task 1.07 is committed and pushed (commit 8a4444c).

## 1. Scope

Roadmap Task 1.08 (`docs/engineering/Master-Development-Roadmap.md`, section "Task 1.08 — Logging and observability foundation"):

- Structured logging.
- Correlation identifiers.
- Request identifiers.
- Error logging.
- Sensitive-data redaction.
- Log levels.
- Health checks.

## 2. Current state (inspected)

| Path | What it does today | Gap for 1.08 |
|---|---|---|
| `backend/app/app_settings/settings/base.py` (`LOG_LEVEL`, `LOGGING`, lines ~111–130) | `LOG_LEVEL` from `DJANGO_LOG_LEVEL` (default INFO). One console handler with a plain text formatter. | Text only, not structured. No request ID. No redaction. |
| `backend/app/app_settings/settings/base.py` (`MIDDLEWARE`, lines 53–61) | Standard Django middleware only. | No request-ID middleware. |
| `backend/app/core/exceptions.py` (Task 1.07) | Logs unhandled exceptions at ERROR with traceback. | Log line has no request ID. Reused as is. |
| `backend/app/core/views.py` | `/health/` returns `{"status": "ok"}` with no DB call. `/health/db/` calls `check_database()`, returns 200 or 503. | Already liveness and readiness in effect. Needs naming and a test. Code unchanged. |
| `backend/app/core/database.py` | `check_database()` never raises and logs no connection detail. | Reused as is. |
| `backend/app/core/constants.py` | Holds `SAFE_INTERNAL_ERROR_MESSAGE`. | Unchanged. |

## 3. Sources consulted (CLAUDE.md section 8a)

| Source | What it says | Effect on this proposal |
|---|---|---|
| `amos-remote` → `AmosProduction` `amos-production-guide-15-observability-monitoring.md` | Structured JSON logs, one object per line, with `timestamp`, `level`, `service`, `route`, `request_id`, `correlation_id`, `latency_ms`, `error_type`. No prompt text, document text, keys or personal data in logs. Split liveness from readiness: liveness proves the process runs, readiness also reaches the database. Log retention set per group. Correlation IDs travel with SQS messages to workers (later phase). | **Adopted:** JSON lines, the field set, no secret or content in logs, liveness and readiness split, request ID at the edge. **Adjusted:** field name `request_id` now (see R1). **Deferred:** SQS correlation (Phase 8/9) and log retention (Phase 12, infrastructure). |
| `amos-remote` → `AmosProduction` `amos-production-guide-15` (OpenTelemetry, ADOT, X-Ray) | Instrument FastAPI, DB and boto3 with OpenTelemetry, export via ADOT sidecar. | **Not adopted now.** New dependency and an ECS sidecar, neither in the approved stack (CLAUDE.md section 9). Raised as R2. |
| `amos-remote` → `AmosProduction` `amos-production-guide-10-security-iam-secrets.md` and `guide-13-auditing-activity-trails.md` | Audit records and logs must not hold secrets or unnecessary personal data. Immutable, append-only audit is a separate store. | **Adopted:** redaction by key and by text pattern. Audit store stays in Task 1.06 `audit` app, not here. |
| `amos-remote` → `AmosDrf` `amos-drf-never.md` | Never hardcode secrets or environment-specific config. Use settings or `os.environ.get`. | **Adopted:** format and level come from settings and env. |
| Context7 → `/django/django` (5.2, `topics/logging.md`, `ref/logging.md`) | LOGGING uses `dictConfig`. Formatters and filters may be given as `"()"` factories, and filters attach to handlers. `CallbackFilter` is available. | **Adopted:** the JSON formatter and the request-context filter are registered as `"()"` factories, attached to the console handler. |
| Python standard library `logging`, `contextvars` | `ContextVar` is per-thread and per-task safe. `LogRecord` extras are attributes on the record. | **Adopted.** No new dependency. JSON built with `json` from the standard library. |
| Project: CLAUDE.md section 6 | No secrets in logs, audit or responses. | **Adopted.** |
| Project: CLAUDE.md section 9 | Do not add dependencies outside the approved stack. | **Adopted:** standard library only. |

Recommendations raised, not applied:

- **R1 — Field name.** Amos uses `correlation_id` for the whole chain (API and workers). This proposal uses `request_id` now, because it is the only ID until workers exist. When Phase 8/9 adds SQS jobs, the job will carry `request_id` as its correlation origin, and the name can be changed then. Recommendation: accept `request_id` now. Cost of renaming later: one formatter key.
- **R2 — OpenTelemetry and ADOT.** Adds tracing, X-Ray and an ECS sidecar. Cost: new packages, an AWS collector, and cost on CloudWatch. Recommendation: decide in Phase 12 (infrastructure and deployment), with the AWS docs checked then. Not in this task.
- **R3 — structlog.** Popular JSON-logging library. Cost: a new dependency, outside the approved stack. Recommendation: not used; standard library is enough for this scope.
- **R4 — Liveness and readiness naming.** Keep the existing paths: `/health/` (liveness) and `/health/db/` (readiness). ECS health-check wiring is Phase 12.

## 4. Design

### 4.1 Request ID

- Incoming header `X-Request-ID` is kept only if it matches `^[A-Za-z0-9_-]{8,64}$`. Anything else (too long, unsafe characters, line breaks, spaces) is replaced by a new UUID4. This blocks header injection and log forging.
- The ID is stored in a `ContextVar` and echoed in the response header `X-Request-ID`.
- The `ContextVar` is reset in a `finally` block, so it does not leak to the next request.
- The request ID is not used for authentication or authorisation. It is for tracing only.

### 4.2 JSON formatter

Each log record is one JSON object: `timestamp` (UTC, millisecond ISO), `level`, `logger`, `message`, `request_id`, plus any extra fields passed through `extra=`. For an exception: `error_type` (class name) and `exception` (traceback text). Both go through the scrubber. `default=str` means an odd value never breaks logging.

### 4.3 Redaction

Two layers:

- **By key:** any extra field or nested dict key matching `password`, `passwd`, `secret`, `token`, `api_key`, `authorization`, `cookie`, `session` (case-insensitive) is replaced by `[REDACTED]`.
- **By text:** in messages and tracebacks, `Bearer <value>` is replaced, then `password=`, `token:`, `api_key=` and similar key-value forms are replaced. The `Bearer` pass runs first, so `Authorization: Bearer x` does not leak `x`.

Redaction never mutates its input.

### 4.4 Access log

One `request_completed` line per request on logger `core.access` at INFO, with `method`, `path` (no query string), `status_code`, `duration_ms`, and `request_id`. Headers and bodies are never logged. The query string is dropped because it can hold tokens.

### 4.5 Error logging

No change to the handler from Task 1.07. Its ERROR lines now carry `request_id` through the filter. Client errors (4xx) are still not logged as errors.

### 4.6 Health checks

No code change to `core/views.py` or `core/database.py`. Tests pin the current behaviour: `/health/` does not call the database (liveness), and both endpoints carry the request-ID header.

### 4.7 Log level and format

- `DJANGO_LOG_LEVEL` (existing) sets the root level. Default INFO.
- `LOG_FORMAT` (new, environment variable) selects the handler formatter: `json` (default) or `text`. Any other value fails at startup, because a wrong key raises `KeyError` in `dictConfig`. This is fail-closed.

## 5. Files (exact paths)

### 5.1 `backend/app/core/observability.py` (new)

Full proposed content:

```python
"""Logging and request correlation (Task 1.08).

- RequestIdMiddleware: one request ID per request, kept from a safe incoming
  X-Request-ID header or generated, echoed in the response, and logged on
  every record. Also writes one access-log line per request.
- RequestContextFilter: copies the current request ID onto each log record.
- JsonFormatter: one JSON object per line, with redaction applied.
- redact_data and scrub_text: remove secret values from data and text.

Standard library only.
"""

import contextvars
import json
import logging
import re
import time
import uuid
from datetime import datetime, timezone

REQUEST_ID_HEADER = "X-Request-ID"
ACCESS_LOGGER_NAME = "core.access"
REDACTED = "[REDACTED]"
NO_REQUEST_ID = "-"

_request_id = contextvars.ContextVar("request_id", default=NO_REQUEST_ID)
_safe_request_id = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
_sensitive_key = re.compile(
    r"password|passwd|secret|token|api[_-]?key|authorization|cookie|session",
    re.IGNORECASE,
)
_bearer_text = re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]+")
_key_value_text = re.compile(
    r"(?i)(password|passwd|secret|token|api[_-]?key|authorization|cookie)"
    r"(\s*[=:]\s*)[^\s,;&\"']+"
)

access_logger = logging.getLogger(ACCESS_LOGGER_NAME)

# Attributes every LogRecord has. Anything else was passed via extra=.
_STANDARD_ATTRIBUTES = frozenset(
    set(vars(logging.LogRecord("", 0, "", 0, "", (), None))) | {"message", "asctime"}
)


def get_request_id():
    """Return the request ID for the current request, or '-' outside one."""
    return _request_id.get()


def scrub_text(text):
    """Replace secret values in free text (messages, tracebacks)."""
    text = _bearer_text.sub(f"Bearer {REDACTED}", text)
    return _key_value_text.sub(lambda m: f"{m.group(1)}{m.group(2)}{REDACTED}", text)


def redact_data(value):
    """Return a copy of value with secret-named keys replaced, recursively."""
    if isinstance(value, dict):
        return {
            key: REDACTED if _sensitive_key.search(str(key)) else redact_data(item)
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [redact_data(item) for item in value]
    return value


class RequestContextFilter(logging.Filter):
    """Add the current request ID to every record that passes the handler."""

    def filter(self, record):
        record.request_id = get_request_id()
        return True


class JsonFormatter(logging.Formatter):
    """Format each record as one JSON object on one line."""

    def format(self, record):
        payload = {
            "timestamp": datetime.fromtimestamp(record.created, timezone.utc)
            .isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "message": scrub_text(record.getMessage()),
            "request_id": getattr(record, "request_id", NO_REQUEST_ID),
        }
        for key, value in vars(record).items():
            if key not in _STANDARD_ATTRIBUTES and key != "request_id":
                payload.update(redact_data({key: value}))
        if record.exc_info:
            payload["error_type"] = record.exc_info[0].__name__
            payload["exception"] = scrub_text(self.formatException(record.exc_info))
        return json.dumps(payload, default=str, ensure_ascii=False)


class RequestIdMiddleware:
    """Set the request ID, echo it, and write the access log line."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        incoming = request.META.get("HTTP_X_REQUEST_ID", "")
        if _safe_request_id.match(incoming):
            request_id = incoming
        else:
            request_id = str(uuid.uuid4())

        token = _request_id.set(request_id)
        started = time.perf_counter()
        status_code = 500
        try:
            response = self.get_response(request)
            status_code = response.status_code
            response[REQUEST_ID_HEADER] = request_id
            return response
        finally:
            access_logger.info(
                "request_completed",
                extra={
                    "request_id": request_id,
                    "method": request.method,
                    "path": request.path,
                    "status_code": status_code,
                    "duration_ms": round((time.perf_counter() - started) * 1000, 1),
                },
            )
            _request_id.reset(token)
```

Notes on the code above:

- `_STANDARD_ATTRIBUTES` is built from a blank `LogRecord`, so it matches the stdlib attributes exactly. `request_id` is excluded from the loop because it is already set.
- `payload.update(redact_data({key: value}))` returns a dict with one key. Redaction is applied to every extra.
- The `finally` block logs with the same `request_id` before the context is reset.

### 5.2 `backend/app/app_settings/settings/base.py` (changed)

Replace the `LOG_LEVEL` and `LOGGING` block (lines ~111–130) with the following, and insert the middleware as the first entry of `MIDDLEWARE`.

```python
LOG_LEVEL = os.environ.get("DJANGO_LOG_LEVEL", "INFO").upper()
LOGGING_FORMAT = os.environ.get("LOG_FORMAT", "json").lower()

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {
        "request_context": {"()": "core.observability.RequestContextFilter"},
    },
    "formatters": {
        "json": {"()": "core.observability.JsonFormatter"},
        "text": {
            "format": "%(asctime)s %(levelname)s %(name)s [%(request_id)s] %(message)s",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": LOGGING_FORMAT,
            "filters": ["request_context"],
        },
    },
    "root": {"handlers": ["console"], "level": LOG_LEVEL},
}
```

And in `MIDDLEWARE`, insert as the first item:

```python
MIDDLEWARE = [
    "core.observability.RequestIdMiddleware",
    "django.middleware.security.SecurityMiddleware",
    # ... the other entries are unchanged
]
```

Note: `LOGGING_FORMAT` must be a key in `formatters`. Any other value makes `dictConfig` fail at startup (fail-closed).

### 5.3 `.env.example` (proposed addition, owner decision)

Add the variable name only, with no value, to `.env.example`:

```
LOG_FORMAT=json
```

`.env.example` is currently modified in the working tree and is not part of this task. Owner to confirm before I edit it.

### 5.4 `backend/app/core/tests/test_observability.py` (new, already written)

Written and in the red state (`ModuleNotFoundError: No module named 'core.observability'`). Full content is in the file.

### 5.5 Unchanged

`core/views.py`, `core/database.py`, `core/exceptions.py`, `core/constants.py`. No migration. No new dependency.

## 6. Database and security impact

- **Database:** none.
- **Security:**
  - Log forging: incoming request IDs are validated against a strict pattern, so line breaks and spaces are rejected. Logs are one line per record, so one request cannot inject a fake log line.
  - Secret leakage: redaction by key and by text pattern. The access log never has query strings, headers or bodies.
  - Information disclosure: the response header carries only a random or client-chosen opaque ID, never internal state.
  - Trust: the request ID is never used for authorisation.
  - Known limit: redaction is pattern-based. A secret with an unexpected key name and no `=`/`:` form will not be caught. Every log call must still avoid passing secrets. Tests cover the known forms.
- **Operations:** logs go to stdout in JSON. Shipping them (CloudWatch, Phase 12) is outside this task.

## 7. Test mapping

| Requirement | Tests in `core/tests/test_observability.py` |
|---|---|
| Request ID generated | `test_request_id_is_generated_when_header_absent` |
| Safe incoming ID kept | `test_valid_incoming_request_id_is_kept` |
| Unsafe incoming ID replaced (length, characters, CRLF injection) | `test_unsafe_incoming_request_id_is_replaced` (parametrised, 5 cases) |
| ID visible to logs during the request | `test_request_id_is_visible_to_logs_during_the_request` |
| ID cleared after the request, also on error | `test_request_id_is_cleared_after_the_request`, `test_request_id_is_cleared_even_when_the_view_raises` |
| Filter adds ID to every record | `test_log_filter_adds_request_id_to_every_record` |
| JSON one object per line, standard keys | `test_json_formatter_outputs_one_json_object_per_line`, `test_json_formatter_includes_standard_keys` |
| Extra fields kept | `test_json_formatter_includes_extra_fields` |
| Exception type and traceback | `test_json_formatter_includes_exception_type_and_traceback_text` |
| Odd values do not break logging | `test_json_formatter_never_fails_on_unserialisable_extra` |
| Redaction by key (7 key names) | `test_sensitive_keys_are_redacted` (parametrised) |
| Non-sensitive keys kept | `test_non_sensitive_keys_are_kept` |
| Redaction recurses, does not mutate | `test_redaction_recurses_into_nested_structures`, `test_redaction_does_not_mutate_the_input` |
| Redaction by text (4 forms) | `test_scrub_text_removes_secret_values` (parametrised) |
| Ordinary text kept | `test_scrub_text_keeps_ordinary_text` |
| Message, extras and traceback all redacted | `test_json_formatter_redacts_message_and_extra_and_traceback` |
| Access log content | `test_access_log_has_path_status_duration_and_request_id` |
| Access log without query string | `test_access_log_never_contains_the_query_string` |
| Access log without headers | `test_access_log_never_contains_headers` |
| Liveness does not touch DB | `test_health_liveness_does_not_touch_the_database` |
| Health responses carry request ID | `test_health_responses_carry_request_id_header` |
| Error log line carries request ID | `test_unhandled_error_log_line_carries_request_id` |
| Default format is JSON | `test_logging_uses_json_formatter_by_default` |
| Middleware first in chain | `test_request_id_middleware_is_registered_first` |
| Log level setting | `test_log_level_defaults_to_info` |

Existing tests in `test_shared_utilities.py`, `test_project_bootstrap.py`, `test_database_foundation.py` and `test_domain_exceptions.py` must still pass unchanged.

## 8. Test run (red state)

Command: `scripts/run-backend-tests.ps1 core/tests/test_observability.py`
Result: collection error, `ModuleNotFoundError: No module named 'core.observability'`. Expected red state. 0 tests ran.

Expected after implementation: all tests in the file pass, and the full suite stays green. Counts reported after the owner incorporates the code.

## 9. Open points for the owner

- **O1 — Field name (R1).** Accept `request_id` now, with a later move to `correlation_id` for workers? Recommendation: yes.
- **O2 — `LOG_FORMAT` default.** JSON in every environment, or text locally? Recommendation: JSON by default; developers can set `LOG_FORMAT=text`.
- **O3 — `.env.example`.** Add `LOG_FORMAT=json` (name only), as in 5.3? Recommendation: yes, after you confirm the file's pending changes.
- **O4 — OpenTelemetry (R2).** Defer to Phase 12? Recommendation: yes.

AWAITING PROJECT-OWNER APPROVAL — DO NOT IMPLEMENT DIRECTLY IN IDE.
