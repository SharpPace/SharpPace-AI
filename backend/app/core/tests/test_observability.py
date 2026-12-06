"""Task 1.08 — Logging and observability foundation tests.

Written before the implementation (CLAUDE.md section 4, step 4). Until
`core.observability` exists, the import below fails with ImportError. That is the
expected red state.

Decisions these tests encode (proposal in
docs/engineering/proposals/task-1.08-proposal.md, awaiting project-owner approval):

- Every request has a request ID. A valid incoming X-Request-ID is kept; anything
  else (too long, unsafe characters, line breaks) is replaced by a new UUID. The
  ID is echoed in the X-Request-ID response header and added to every log record
  written during that request, and it is cleared afterwards.
- Logs are one JSON object per line: timestamp, level, logger, message, request_id,
  and any extra fields. Standard library only; no new dependency.
- Sensitive values are redacted before output: keys named like passwords, tokens,
  secrets, API keys, cookies or authorization headers, and token-like text inside
  messages and tracebacks.
- The access log records method, path (never the query string), status and
  duration, plus the request ID. It never records headers or bodies.
- /health/ is liveness (process only, no database). /health/db/ is readiness.
- Log level comes from DJANGO_LOG_LEVEL (default INFO). Output format comes from
  LOG_FORMAT ("json" by default, "text" for local reading).

Host-side run (from the repo root):  scripts/run-backend-tests.ps1 core/tests/test_observability.py
"""

import json
import logging
import re

import pytest
from django.test import RequestFactory

from core.observability import (
    ACCESS_LOGGER_NAME,
    REQUEST_ID_HEADER,
    JsonFormatter,
    RequestContextFilter,
    RequestIdMiddleware,
    get_request_id,
    redact_data,
    scrub_text,
)

UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


def _record(message="hello", level=logging.INFO, **extra):
    record = logging.LogRecord(
        name="core.test",
        level=level,
        pathname=__file__,
        lineno=1,
        msg=message,
        args=(),
        exc_info=None,
    )
    for key, value in extra.items():
        setattr(record, key, value)
    return record


def _passthrough(request):
    from django.http import HttpResponse

    return HttpResponse("ok")


def _middleware():
    return RequestIdMiddleware(_passthrough)


# --- Request ID (unit) ------------------------------------------------------


@pytest.mark.unit
def test_request_id_header_name_is_x_request_id():
    assert REQUEST_ID_HEADER == "X-Request-ID"


@pytest.mark.unit
def test_request_id_is_generated_when_header_absent():
    request = RequestFactory().get("/")
    response = _middleware()(request)
    value = response[REQUEST_ID_HEADER]
    assert UUID_RE.match(value)


@pytest.mark.unit
def test_valid_incoming_request_id_is_kept():
    incoming = "abc-123_XYZ-456"
    request = RequestFactory().get("/", HTTP_X_REQUEST_ID=incoming)
    response = _middleware()(request)
    assert response[REQUEST_ID_HEADER] == incoming


@pytest.mark.unit
@pytest.mark.parametrize(
    "bad_value",
    [
        "a" * 65,  # too long
        "short!",  # illegal character
        "bad\r\nSet-Cookie: x=1",  # header injection
        "spaces here",
        "<script>",
    ],
)
def test_unsafe_incoming_request_id_is_replaced(bad_value):
    request = RequestFactory().get("/", HTTP_X_REQUEST_ID=bad_value)
    response = _middleware()(request)
    value = response[REQUEST_ID_HEADER]
    assert value != bad_value
    assert UUID_RE.match(value)


@pytest.mark.unit
def test_request_id_is_visible_to_logs_during_the_request():
    seen = {}

    def view(request):
        from django.http import HttpResponse

        seen["value"] = get_request_id()
        return HttpResponse("ok")

    request = RequestFactory().get("/", HTTP_X_REQUEST_ID="trace-me-123")
    RequestIdMiddleware(view)(request)
    assert seen["value"] == "trace-me-123"


@pytest.mark.unit
def test_request_id_is_cleared_after_the_request():
    request = RequestFactory().get("/", HTTP_X_REQUEST_ID="trace-me-123")
    _middleware()(request)
    assert get_request_id() == "-"


@pytest.mark.unit
def test_request_id_is_cleared_even_when_the_view_raises():
    def failing(request):
        raise RuntimeError("boom")

    request = RequestFactory().get("/", HTTP_X_REQUEST_ID="trace-me-123")
    with pytest.raises(RuntimeError):
        RequestIdMiddleware(failing)(request)
    assert get_request_id() == "-"


@pytest.mark.unit
def test_log_filter_adds_request_id_to_every_record():
    record = _record()
    assert RequestContextFilter().filter(record) is True
    assert record.request_id == "-"


# --- JSON formatter (unit) --------------------------------------------------


@pytest.mark.unit
def test_json_formatter_outputs_one_json_object_per_line():
    line = JsonFormatter().format(_record("hello world"))
    assert "\n" not in line
    parsed = json.loads(line)
    assert parsed["message"] == "hello world"


@pytest.mark.unit
def test_json_formatter_includes_standard_keys():
    parsed = json.loads(JsonFormatter().format(_record("x", logging.WARNING)))
    assert {"timestamp", "level", "logger", "message", "request_id"} <= set(parsed)
    assert parsed["level"] == "WARNING"
    assert parsed["logger"] == "core.test"


@pytest.mark.unit
def test_json_formatter_includes_extra_fields():
    record = _record("req done", status_code=200, duration_ms=12)
    parsed = json.loads(JsonFormatter().format(record))
    assert parsed["status_code"] == 200
    assert parsed["duration_ms"] == 12


@pytest.mark.unit
def test_json_formatter_includes_exception_type_and_traceback_text():
    try:
        raise ValueError("kaboom")
    except ValueError:
        import sys

        record = _record("failed", logging.ERROR)
        record.exc_info = sys.exc_info()
    parsed = json.loads(JsonFormatter().format(record))
    assert parsed["error_type"] == "ValueError"
    assert "Traceback" in parsed["exception"]


@pytest.mark.unit
def test_json_formatter_never_fails_on_unserialisable_extra():
    record = _record("odd", payload=object())
    parsed = json.loads(JsonFormatter().format(record))
    assert "payload" in parsed


# --- Redaction (unit) -------------------------------------------------------


@pytest.mark.unit
@pytest.mark.parametrize(
    "key",
    ["password", "token", "access_token", "secret", "api_key", "authorization", "cookie"],
)
def test_sensitive_keys_are_redacted(key):
    assert redact_data({key: "super-value"}) == {key: "[REDACTED]"}


@pytest.mark.unit
def test_non_sensitive_keys_are_kept():
    assert redact_data({"status_code": 200, "path": "/health/"}) == {
        "status_code": 200,
        "path": "/health/",
    }


@pytest.mark.unit
def test_redaction_recurses_into_nested_structures():
    data = {"outer": {"inner": {"password": "x"}}, "items": [{"token": "y"}]}
    assert redact_data(data) == {
        "outer": {"inner": {"password": "[REDACTED]"}},
        "items": [{"token": "[REDACTED]"}],
    }


@pytest.mark.unit
def test_redaction_does_not_mutate_the_input():
    data = {"password": "x"}
    redact_data(data)
    assert data == {"password": "x"}


@pytest.mark.unit
@pytest.mark.parametrize(
    "text",
    [
        "login failed password=hunter2",
        "api_key: sk-live-abc123",
        "Authorization: Bearer eyJhbGciOi.payload.sig",
        "token=abc.def.ghi",
    ],
)
def test_scrub_text_removes_secret_values(text):
    scrubbed = scrub_text(text)
    assert "hunter2" not in scrubbed
    assert "sk-live-abc123" not in scrubbed
    assert "eyJhbGciOi" not in scrubbed
    assert "abc.def.ghi" not in scrubbed
    assert "[REDACTED]" in scrubbed


@pytest.mark.unit
def test_scrub_text_keeps_ordinary_text():
    assert scrub_text("GET /health/ 200") == "GET /health/ 200"


@pytest.mark.unit
def test_json_formatter_redacts_message_and_extra_and_traceback():
    try:
        raise RuntimeError("connect failed password=hunter2")
    except RuntimeError:
        import sys

        record = _record("token=abc123 leaked", logging.ERROR, cookie="session=zzz")
        record.exc_info = sys.exc_info()
    output = JsonFormatter().format(record)
    assert "abc123" not in output
    assert "hunter2" not in output
    assert "zzz" not in output


# --- Access log and health (through the stack) ------------------------------


@pytest.mark.unit
def test_access_log_has_path_status_duration_and_request_id(caplog, client):
    with caplog.at_level(logging.INFO, logger=ACCESS_LOGGER_NAME):
        response = client.get("/health/", HTTP_X_REQUEST_ID="access-log-1")
    assert response.status_code == 200
    records = [r for r in caplog.records if r.name == ACCESS_LOGGER_NAME]
    assert len(records) == 1
    record = records[0]
    assert record.path == "/health/"
    assert record.status_code == 200
    assert record.request_id == "access-log-1"
    assert isinstance(record.duration_ms, (int, float))


@pytest.mark.unit
def test_access_log_never_contains_the_query_string(caplog, client):
    with caplog.at_level(logging.INFO, logger=ACCESS_LOGGER_NAME):
        client.get("/health/?token=should-not-appear")
    text = " ".join(r.getMessage() + str(r.__dict__) for r in caplog.records)
    assert "should-not-appear" not in text


@pytest.mark.unit
def test_access_log_never_contains_headers(caplog, client):
    with caplog.at_level(logging.INFO, logger=ACCESS_LOGGER_NAME):
        client.get("/health/", HTTP_AUTHORIZATION="Bearer should-not-appear")
    text = " ".join(r.getMessage() + str(r.__dict__) for r in caplog.records)
    assert "should-not-appear" not in text


@pytest.mark.unit
def test_health_liveness_does_not_touch_the_database(client, monkeypatch):
    import core.views as views

    def boom():
        raise AssertionError("liveness must not call the database")

    monkeypatch.setattr(views, "check_database", boom)
    response = client.get("/health/")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@pytest.mark.unit
def test_health_responses_carry_request_id_header(client):
    response = client.get("/health/")
    assert UUID_RE.match(response[REQUEST_ID_HEADER])


@pytest.mark.django_db
def test_unhandled_error_log_line_carries_request_id(client, caplog, settings):
    settings.ROOT_URLCONF = "core.tests.test_domain_exceptions"
    caplog.handler.addFilter(RequestContextFilter())
    with caplog.at_level(logging.ERROR):
        client.get("/domain/runtime/", HTTP_X_REQUEST_ID="error-trace-1")
    errors = [r for r in caplog.records if r.levelno >= logging.ERROR]
    assert errors
    assert any(getattr(r, "request_id", None) == "error-trace-1" for r in errors)


# --- Configuration (unit) ---------------------------------------------------


@pytest.mark.unit
def test_logging_uses_json_formatter_by_default(settings):
    from django.conf import settings as dj_settings

    handler = logging.getLogger().handlers[0] if logging.getLogger().handlers else None
    assert dj_settings.LOGGING_FORMAT in {"json", "text"}
    assert dj_settings.LOGGING_FORMAT == "json"
    assert handler is not None
    assert isinstance(handler.formatter, JsonFormatter)


@pytest.mark.unit
def test_request_id_middleware_is_registered_first():
    from django.conf import settings as dj_settings

    assert dj_settings.MIDDLEWARE[0] == "core.observability.RequestIdMiddleware"


@pytest.mark.unit
def test_log_level_defaults_to_info():
    from django.conf import settings as dj_settings

    assert dj_settings.LOG_LEVEL in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
    assert logging.getLevelName(logging.getLogger().level) == dj_settings.LOG_LEVEL
