"""Audit writers (Tasks 2.09, 3.06, 4.14). Callers pass ids and codes only."""

import json

from audit.models import AuditEvent, AuthorizationAuditEvent
from core.exceptions import DomainValidationError

REDACTED_PAYLOAD_MAX_BYTES = 8 * 1024


def record_event(*, event_type, outcome, user=None, reason=""):
    return AuditEvent.objects.create(
        event_type=event_type, outcome=outcome, user=user, reason=reason
    )


def record_authorization_event(
    *,
    event_type,
    organisation=None,
    actor_membership=None,
    actor_type="member",
    target_type="",
    target_ref="",
    correlation_id="",
    context=None,
):
    return AuthorizationAuditEvent.objects.create(
        event_type=event_type,
        organisation=organisation,
        actor_membership=actor_membership,
        actor_type=actor_type,
        target_type=target_type,
        target_ref=target_ref,
        correlation_id=correlation_id,
        context=context or {},
    )


def record_domain_event(
    *,
    event_type,
    entity_type="",
    entity_ref="",
    actor_type="member",
    organisation_id=None,
    actor_membership_id=None,
    actor_user_id=None,
    correlation_id="",
    redacted_payload=None,
):
    """Write one append-only DomainAuditEvent. Caller passes already-redacted,
    non-secret payloads only (see §8 allowlist)."""
    from audit.models import DomainAuditEvent  # noqa: PLC0415

    payload = redacted_payload or {}
    if len(json.dumps(payload).encode("utf-8")) > REDACTED_PAYLOAD_MAX_BYTES:
        raise DomainValidationError("redacted_payload is larger than 8 KB.")

    return DomainAuditEvent.objects.create(
        event_type=event_type,
        entity_type=entity_type,
        entity_ref=entity_ref,
        actor_type=actor_type,
        organisation_id=organisation_id,
        actor_membership_id=actor_membership_id,
        actor_user_id=actor_user_id,
        correlation_id=correlation_id,
        redacted_payload=payload,
    )
