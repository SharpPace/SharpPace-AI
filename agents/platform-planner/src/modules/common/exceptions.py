"""Domain exceptions mapped to HTTP responses in one place (see main.py)."""

from __future__ import annotations


class DomainError(Exception):
    status_code = 500
    code = "internal_error"

    def __init__(self, message: str | None = None) -> None:
        super().__init__(message or self.code)
        self.message = message or self.code


class NotAuthenticatedError(DomainError):
    status_code = 401
    code = "not_authenticated"


class PayloadTooLargeError(DomainError):
    status_code = 413
    code = "payload_too_large"


class ValidationFailedError(DomainError):
    status_code = 422
    code = "validation_error"


class ServiceUnavailableError(DomainError):
    status_code = 503
    code = "service_unavailable"
