"""Ingestion error taxonomy.

Retry policy is decided by exception class, never by message text. Error
messages are not logged or sent to Django: only `error_code` is (no secrets,
no raw URLs, no content).
"""

from __future__ import annotations


class IngestionError(Exception):
    """Base class for every ingestion failure."""

    error_code: str = "ingestion_failed"


class TransientIngestionError(IngestionError):
    """Retryable: timeouts, provider throttling, database or callback unavailable."""

    error_code = "transient"


class TerminalIngestionError(IngestionError):
    """Not retryable: malformed message, invalid or encrypted file, unusable content."""

    error_code = "terminal"


class IngestionSecurityError(TerminalIngestionError):
    """Policy violation (SSRF, allowlist, byte or page cap, unsafe file). Never
    retried."""

    error_code = "security_policy"


def failure_code(exc: BaseException) -> str:
    """Redacted code for a failure. Unknown exceptions map to 'unexpected'."""
    if isinstance(exc, IngestionError):
        return exc.error_code
    return "unexpected"
