"""Integration services: connect, validate, rotate, disconnect (Tasks 4.13, 8.11).

Business rules live here; views only wire request, permission, serializer and service.
Credentials pass through these functions in memory only and go to the secret store. They
are never written to the database, the audit trail or the logs, and error messages never
echo submitted values. Provider failures are reduced to allowlisted codes.
"""

import logging

from django.db import IntegrityError, transaction
from django.utils import timezone

from core.audit import record_domain_event
from core.exceptions import (
    DomainConflictError,
    DomainServiceUnavailableError,
    DomainValidationError,
)
from core.tenancy import get_tenant_object_or_404
from integrations import providers
from integrations.models import IntegrationConnection
from integrations.secret_store import (
    SecretNotFoundError,
    SecretStoreError,
    get_secret_store,
)

logger = logging.getLogger(__name__)

STORE_UNAVAILABLE = "Credential storage is unavailable. Try again later."
CREDENTIALS_UNAVAILABLE = "credentials_unavailable"
DISCONNECTED = IntegrationConnection.Status.DISCONNECTED


# --- helpers -----------------------------------------------------------------------


def _provider(integration_type):
    provider = providers.get_provider(integration_type)
    if provider is None:
        raise DomainValidationError("Unknown integration type.")
    return provider


def _clean(serializer_class, data, label):
    """Validate ``data`` with the provider serializer. Reports field names, never values."""
    if not isinstance(data, dict):
        raise DomainValidationError(f"Invalid {label}.")
    serializer = serializer_class(data=data)
    unknown = set(data) - set(serializer.fields)
    valid = serializer.is_valid()
    if unknown or not valid:
        fields = sorted(set(serializer.errors) | unknown)
        raise DomainValidationError(f"Invalid {label}: {', '.join(fields)}.")
    return dict(serializer.validated_data)


def _payload(connection, **extra):
    return {
        "integration_type": connection.integration_type,
        "status": connection.status,
        "credential_version": connection.credential_version,
        **extra,
    }


def _audit(connection, event_type, actor, actor_membership, **extra):
    record_domain_event(
        event_type=event_type,
        entity_type="integration_connection",
        entity_ref=str(connection.public_id),
        organisation_id=connection.organisation_id,
        actor_user_id=getattr(actor, "pk", None),
        actor_membership_id=getattr(actor_membership, "pk", None),
        redacted_payload=_payload(connection, **extra),
    )


def _fresh(connection, *, lock=False):
    queryset = IntegrationConnection.objects.select_related("organisation")
    return (queryset.select_for_update() if lock else queryset).get(pk=connection.pk)


def _revoke_quietly(store, ref, organisation_id):
    try:
        store.revoke(ref, organisation_id=organisation_id)
    except SecretStoreError:
        logger.error("integration_secret_cleanup_failed")


def _org_id(connection):
    return str(connection.organisation.public_id)


# --- lookup ------------------------------------------------------------------------


def get_connection(organisation, public_id):
    """Tenant-scoped lookup. Missing or foreign is a 404 (existence does not leak)."""
    return get_tenant_object_or_404(
        IntegrationConnection.objects.all(), organisation, public_id=public_id
    )


def list_connections(organisation, *, include_disconnected=False):
    queryset = IntegrationConnection.objects.for_organisation(organisation)
    if not include_disconnected:
        queryset = queryset.exclude(status=DISCONNECTED)
    return queryset


def resolve_integration(organisation_public_id, integration_type):
    """Answer the agent's per-call lookup (Task 8.09): one query, no secrets.

    Only a connected integration is available. An unknown organisation answers exactly
    like an organisation with no connection, so the route is not an existence oracle.
    """
    answer = {
        "organisation_id": str(organisation_public_id),
        "integration_type": integration_type,
        "available": False,
        "status": "none",
    }
    connection = (
        IntegrationConnection.objects.filter(
            organisation__public_id=organisation_public_id, integration_type=integration_type
        )
        .exclude(status=DISCONNECTED)
        .first()
    )
    if connection is None:
        return answer
    answer["status"] = connection.status
    if connection.status != IntegrationConnection.Status.CONNECTED:
        return answer
    return {
        **answer,
        "available": True,
        "connection_id": str(connection.public_id),
        "config": connection.config,
        "credential_version": connection.credential_version,
    }


# --- connect -----------------------------------------------------------------------


def connect_integration(
    *, organisation, actor, actor_membership, integration_type, name, config, credentials
):
    """Create a pending connection and store its credentials in the secret store."""
    provider = _provider(integration_type)
    config = _clean(provider.config_serializer, config, "config")
    credentials = _clean(provider.credential_serializer, credentials, "credentials")
    live = IntegrationConnection.objects.for_organisation(organisation).filter(
        integration_type=integration_type
    )
    if live.exclude(status=DISCONNECTED).exists():
        raise DomainConflictError("This integration is already connected.")

    store = get_secret_store()
    try:
        with transaction.atomic():
            connection = IntegrationConnection.objects.create(
                organisation=organisation,
                integration_type=integration_type,
                name=name,
                config=config,
            )
            try:
                handle = store.put(
                    organisation_id=str(organisation.public_id),
                    connection_id=str(connection.public_id),
                    secret=credentials,
                )
            except SecretStoreError:
                raise DomainServiceUnavailableError(STORE_UNAVAILABLE) from None
            try:
                connection.credential_ref = handle.ref
                connection.credential_version = 1
                connection.save(
                    update_fields=["credential_ref", "credential_version", "updated_at"]
                )
                _audit(connection, "integration.connected", actor, actor_membership)
            except BaseException:
                _revoke_quietly(store, handle.ref, str(organisation.public_id))
                raise
    except IntegrityError:
        raise DomainConflictError("This integration is already connected.") from None
    return connection


# --- validate ----------------------------------------------------------------------


def _record_validation(connection, actor, actor_membership, error_code=None):
    with transaction.atomic():
        connection = _fresh(connection, lock=True)
        if connection.status == DISCONNECTED:
            raise DomainValidationError("This integration is disconnected.")
        if error_code is None:
            connection.status = IntegrationConnection.Status.CONNECTED
            connection.last_validated_at = timezone.now()
            connection.last_error_code = ""
            connection.last_error_at = None
        else:
            connection.status = IntegrationConnection.Status.ERROR
            connection.last_error_code = error_code
            connection.last_error_at = timezone.now()
        connection.save(
            update_fields=[
                "status",
                "last_validated_at",
                "last_error_code",
                "last_error_at",
                "updated_at",
            ]
        )
        if error_code is None:
            _audit(connection, "integration.validated", actor, actor_membership)
        else:
            _audit(
                connection,
                "integration.validation_failed",
                actor,
                actor_membership,
                error_code=error_code,
            )
    return connection


def validate_connection(connection, *, actor, actor_membership):
    """Ask the provider whether the stored credentials work. Provider failure is a state."""
    connection = _fresh(connection)
    if connection.status == DISCONNECTED:
        raise DomainValidationError("This integration is disconnected.")
    provider = _provider(connection.integration_type)
    try:
        credentials = get_secret_store().get(
            connection.credential_ref, organisation_id=_org_id(connection)
        )
    except SecretNotFoundError:
        return _record_validation(connection, actor, actor_membership, CREDENTIALS_UNAVAILABLE)
    except SecretStoreError:
        raise DomainServiceUnavailableError(STORE_UNAVAILABLE) from None

    error_code = None
    try:
        provider.validate_connection(dict(connection.config), credentials)
    except providers.ProviderValidationError as exc:
        error_code = exc.code
    except Exception as exc:  # noqa: BLE001 - provider text and traceback are never kept
        error_code = providers.FALLBACK_ERROR_CODE
        logger.warning(
            "integration_provider_failed",
            extra={
                "integration_type": connection.integration_type,
                "error_type": type(exc).__name__,
            },
        )
    return _record_validation(connection, actor, actor_membership, error_code)


# --- rotate ------------------------------------------------------------------------


def rotate_credentials(connection, *, actor, actor_membership, credentials):
    """Replace the stored credentials. The connection goes back to pending until validated."""
    connection = _fresh(connection)
    if connection.status == DISCONNECTED:
        raise DomainValidationError("This integration is disconnected.")
    provider = _provider(connection.integration_type)
    credentials = _clean(provider.credential_serializer, credentials, "credentials")

    store = get_secret_store()
    with transaction.atomic():
        connection = _fresh(connection, lock=True)
        if connection.status == DISCONNECTED:
            raise DomainValidationError("This integration is disconnected.")
        organisation_id = _org_id(connection)
        try:
            try:
                store.rotate(
                    connection.credential_ref, organisation_id=organisation_id, secret=credentials
                )
            except SecretNotFoundError:
                # The secret was removed out of band: write the new one under the same reference.
                store.put(
                    organisation_id=organisation_id,
                    connection_id=str(connection.public_id),
                    secret=credentials,
                )
        except SecretStoreError:
            raise DomainServiceUnavailableError(STORE_UNAVAILABLE) from None
        connection.credential_version += 1
        connection.status = IntegrationConnection.Status.PENDING
        connection.last_validated_at = None
        connection.last_error_code = ""
        connection.last_error_at = None
        connection.save(
            update_fields=[
                "credential_version",
                "status",
                "last_validated_at",
                "last_error_code",
                "last_error_at",
                "updated_at",
            ]
        )
        _audit(connection, "integration.credentials_rotated", actor, actor_membership)
    return connection


# --- disconnect --------------------------------------------------------------------


def disconnect_integration(connection, *, actor, actor_membership):
    """Revoke the credentials, then mark the connection disconnected."""
    with transaction.atomic():
        connection = _fresh(connection, lock=True)
        if connection.status == DISCONNECTED:
            raise DomainValidationError("This integration is already disconnected.")
        try:
            get_secret_store().revoke(
                connection.credential_ref, organisation_id=_org_id(connection)
            )
        except SecretNotFoundError:
            pass  # already gone: the goal (no live credentials) is met
        except SecretStoreError:
            raise DomainServiceUnavailableError(STORE_UNAVAILABLE) from None
        connection.status = DISCONNECTED
        connection.credential_ref = ""
        connection.last_error_code = ""
        connection.last_error_at = None
        connection.save(
            update_fields=[
                "status",
                "credential_ref",
                "last_error_code",
                "last_error_at",
                "updated_at",
            ]
        )
        _audit(connection, "integration.disconnected", actor, actor_membership)
    return connection
