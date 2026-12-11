"""Tool errors. Messages here are for logs and tests only, never for the model."""

from __future__ import annotations


class ToolError(Exception):
    """Base class for tool registry and gateway errors."""


class DuplicateToolError(ToolError):
    """A tool with this name is already registered."""


class InvalidToolError(ToolError):
    """A tool definition breaks a registration rule."""


class ToolProviderError(ToolError):
    """A tool's upstream failed. ``retryable`` is only honoured for read tools."""

    def __init__(self, message: str, *, retryable: bool = False) -> None:
        super().__init__(message)
        self.retryable = retryable


class IntegrationLookupError(ToolError):
    """The integration lookup failed. Fail closed; messages name no ids or URLs."""


class ToolValidationError(ToolError):
    """The independent validator refused a call. ``code`` is a gateway error code."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class TenantMismatchError(ToolValidationError):
    """A resource or binding belongs to another organisation."""

    def __init__(self) -> None:
        super().__init__("tenant_mismatch")
