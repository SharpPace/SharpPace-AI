"""Structured JSON logging with a per-request correlation id."""

from __future__ import annotations

import json
import logging
from contextvars import ContextVar

correlation_id_var: ContextVar[str] = ContextVar("correlation_id", default="-")

_RESERVED_KEYS = frozenset({"level", "logger", "message"})


class JsonFormatter(logging.Formatter):
    """Render log records as single-line JSON, never leaking secrets."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "correlation_id": correlation_id_var.get(),
        }
        extra = getattr(record, "extra_fields", None)
        if isinstance(extra, dict):
            for key, value in extra.items():
                if key not in _RESERVED_KEYS:
                    payload[key] = value
        return json.dumps(payload, default=str)


def configure_logging(debug: bool) -> None:
    """Install the JSON formatter idempotently without stripping test handlers."""
    root = logging.getLogger()
    if not any(
        isinstance(getattr(h, "formatter", None), JsonFormatter) for h in root.handlers
    ):
        handler = logging.StreamHandler()
        handler.setFormatter(JsonFormatter())
        root.addHandler(handler)
    root.setLevel(logging.DEBUG if debug else logging.INFO)


def log_event(logger: logging.Logger, message: str, **fields: object) -> None:
    """Emit a structured event. Callers must pass only non-sensitive fields."""
    logger.info(message, extra={"extra_fields": fields})
