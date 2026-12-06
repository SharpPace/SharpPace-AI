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
            "timestamp": datetime.fromtimestamp(record.created, timezone.utc).isoformat(
                timespec="milliseconds"
            ),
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
    """Set the request ID, echo it, and write the access-log line."""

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
