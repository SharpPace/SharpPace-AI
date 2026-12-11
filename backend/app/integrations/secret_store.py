"""Cloud-portable secret store for integration credentials (Task 8.11).

Credentials never touch the database or the logs. A connection row keeps only the opaque
reference returned by ``put``. Every reference is tenant scoped
(``<prefix>/<organisation public id>/<connection public id>``) and every read, rotation
and revocation passes the caller's organisation, so a reference from another tenant is
refused before any backend call (CLAUDE.md section 6).

Backends: ``InMemorySecretStore`` (development and tests only) and
``AwsSecretsManagerStore``. A GCP backend is deferred (owner decision, 2026-12-11).
Error messages are fixed strings: provider text and secret values never appear in them.
"""

import json
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
from typing import Protocol

from botocore.exceptions import BotoCoreError, ClientError
from django.conf import settings

MAX_SECRET_BYTES = 8 * 1024
MAX_SECRET_FIELDS = 20
MAX_FIELD_NAME_LENGTH = 64

GENERIC_ERROR = "The secret store could not complete the request."
NOT_FOUND_ERROR = "Secret not found."


class SecretStoreError(Exception):
    """The secret store failed or the request was invalid. Never carries secret text."""

    def __init__(self, message=GENERIC_ERROR):
        super().__init__(message)


class SecretNotFoundError(SecretStoreError):
    """No such secret for this tenant (missing, revoked, malformed or foreign reference)."""

    def __init__(self, message=NOT_FOUND_ERROR):
        super().__init__(message)


@dataclass(frozen=True)
class SecretHandle:
    """Opaque reference to a stored secret. Holds no secret material."""

    ref: str
    version_id: str


class SecretStore(Protocol):
    def put(
        self, *, organisation_id: str, connection_id: str, secret: Mapping[str, str]
    ) -> SecretHandle: ...

    def get(self, ref: str, *, organisation_id: str) -> dict[str, str]: ...

    def rotate(
        self, ref: str, *, organisation_id: str, secret: Mapping[str, str]
    ) -> SecretHandle: ...

    def revoke(self, ref: str, *, organisation_id: str) -> None: ...


def _uuid_text(value):
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, AttributeError, TypeError):
        raise SecretStoreError("Invalid identifier.") from None


def _validate_secret(secret):
    if not isinstance(secret, Mapping) or not 1 <= len(secret) <= MAX_SECRET_FIELDS:
        raise SecretStoreError("Invalid secret payload.")
    for key, value in secret.items():
        if (
            not isinstance(key, str)
            or not 1 <= len(key) <= MAX_FIELD_NAME_LENGTH
            or not isinstance(value, str)
            or not value
        ):
            raise SecretStoreError("Invalid secret payload.")
    encoded = json.dumps(dict(secret), separators=(",", ":"))
    if len(encoded.encode("utf-8")) > MAX_SECRET_BYTES:
        raise SecretStoreError("Invalid secret payload.")
    return encoded


class _TenantScopedStore:
    """Reference format and tenant checks shared by every backend."""

    def __init__(self, prefix):
        self.prefix = prefix.strip("/")

    def _new_ref(self, organisation_id, connection_id):
        return f"{self.prefix}/{_uuid_text(organisation_id)}/{_uuid_text(connection_id)}"

    def _check_ref(self, ref, organisation_id):
        """Return ref when it is exactly <prefix>/<this organisation>/<connection uuid>."""
        try:
            organisation = _uuid_text(organisation_id)
            if not isinstance(ref, str):
                raise SecretNotFoundError
            parts = ref.split("/")
            prefix_parts = self.prefix.split("/")
            if len(parts) != len(prefix_parts) + 2 or parts[:-2] != prefix_parts:
                raise SecretNotFoundError
            org_part, connection_part = parts[-2:]
            if org_part != organisation or connection_part != _uuid_text(connection_part):
                raise SecretNotFoundError
        except SecretStoreError:
            raise SecretNotFoundError from None
        return ref


class InMemorySecretStore(_TenantScopedStore):
    """Development and test backend. Production settings refuse it."""

    def __init__(self, prefix="sharppace/dev/integrations"):
        super().__init__(prefix)
        self._items = {}

    def __repr__(self):
        return f"InMemorySecretStore(prefix={self.prefix!r}, secrets={len(self._items)})"

    __str__ = __repr__

    def count(self):
        return len(self._items)

    def put(self, *, organisation_id, connection_id, secret):
        _validate_secret(secret)
        ref = self._new_ref(organisation_id, connection_id)
        if ref in self._items:
            raise SecretStoreError
        self._items[ref] = (1, dict(secret))
        return SecretHandle(ref=ref, version_id="v1")

    def get(self, ref, *, organisation_id):
        self._check_ref(ref, organisation_id)
        if ref not in self._items:
            raise SecretNotFoundError
        return dict(self._items[ref][1])

    def rotate(self, ref, *, organisation_id, secret):
        self._check_ref(ref, organisation_id)
        _validate_secret(secret)
        if ref not in self._items:
            raise SecretNotFoundError
        version = self._items[ref][0] + 1
        self._items[ref] = (version, dict(secret))
        return SecretHandle(ref=ref, version_id=f"v{version}")

    def revoke(self, ref, *, organisation_id):
        self._check_ref(ref, organisation_id)
        self._items.pop(ref, None)


class AwsSecretsManagerStore(_TenantScopedStore):
    """AWS Secrets Manager backend. Takes a boto3 ``secretsmanager`` client."""

    def __init__(self, client, prefix):
        super().__init__(prefix)
        self._client = client

    def __repr__(self):
        return f"AwsSecretsManagerStore(prefix={self.prefix!r})"

    __str__ = __repr__

    def _call(self, operation, **params):
        try:
            return getattr(self._client, operation)(**params)
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") == "ResourceNotFoundException":
                raise SecretNotFoundError from None
            raise SecretStoreError from None
        except BotoCoreError:
            raise SecretStoreError from None

    def put(self, *, organisation_id, connection_id, secret):
        encoded = _validate_secret(secret)
        ref = self._new_ref(organisation_id, connection_id)
        response = self._call(
            "create_secret",
            Name=ref,
            SecretString=encoded,
            Tags=[
                {"Key": "sharppace:organisation", "Value": _uuid_text(organisation_id)},
                {"Key": "sharppace:connection", "Value": _uuid_text(connection_id)},
            ],
        )
        return SecretHandle(ref=ref, version_id=response.get("VersionId", ""))

    def get(self, ref, *, organisation_id):
        self._check_ref(ref, organisation_id)
        response = self._call("get_secret_value", SecretId=ref)
        text = response.get("SecretString")
        if not isinstance(text, str):
            raise SecretStoreError
        try:
            parsed = json.loads(text)
        except ValueError:
            raise SecretStoreError from None
        if not isinstance(parsed, dict) or not all(
            isinstance(k, str) and isinstance(v, str) for k, v in parsed.items()
        ):
            raise SecretStoreError
        return parsed

    def rotate(self, ref, *, organisation_id, secret):
        self._check_ref(ref, organisation_id)
        encoded = _validate_secret(secret)
        response = self._call("put_secret_value", SecretId=ref, SecretString=encoded)
        return SecretHandle(ref=ref, version_id=response.get("VersionId", ""))

    def revoke(self, ref, *, organisation_id):
        self._check_ref(ref, organisation_id)
        try:
            self._call("delete_secret", SecretId=ref, ForceDeleteWithoutRecovery=True)
        except SecretNotFoundError:
            return


@lru_cache(maxsize=1)
def get_secret_store():
    """One store per process, chosen by settings.CREDENTIAL_STORE_BACKEND."""
    backend = settings.CREDENTIAL_STORE_BACKEND
    if backend == "memory":
        return InMemorySecretStore(prefix=settings.CREDENTIAL_STORE_PREFIX)
    if backend == "aws":
        import boto3  # noqa: PLC0415 - only needed for the AWS backend

        client = boto3.client(
            "secretsmanager", region_name=settings.CREDENTIAL_STORE_REGION or None
        )
        return AwsSecretsManagerStore(client, prefix=settings.CREDENTIAL_STORE_PREFIX)
    raise SecretStoreError("Unknown secret store backend.")
