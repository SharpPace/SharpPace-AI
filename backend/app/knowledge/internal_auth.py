"""Signing and verification of the signed internal requests (Option A, Task 7.02b).

The implementation now lives in `core.internal_auth` (Task 8.09), so other apps can serve
internal routes without importing `knowledge`. This module keeps the old import path and
the `_nonce_client` hook that the knowledge tests patch.
"""

from core.internal_auth import (
    NONCE_HEADER,
    OUTBOUND_NONCE_HEADER,
    OUTBOUND_SIGNATURE_HEADER,
    OUTBOUND_TIMESTAMP_HEADER,
    SIGNATURE_HEADER,
    TIMESTAMP_HEADER,
    InternalAuthError,
    sign_request,
)
from core.internal_auth import (
    nonce_client as _nonce_client,
)
from core.internal_auth import verify_internal_request as _verify_internal_request

__all__ = [
    "NONCE_HEADER",
    "OUTBOUND_NONCE_HEADER",
    "OUTBOUND_SIGNATURE_HEADER",
    "OUTBOUND_TIMESTAMP_HEADER",
    "SIGNATURE_HEADER",
    "TIMESTAMP_HEADER",
    "InternalAuthError",
    "sign_request",
    "verify_internal_request",
]


def verify_internal_request(*, method, path, headers, body):
    return _verify_internal_request(
        method=method, path=path, headers=headers, body=body, store=_nonce_client()
    )
