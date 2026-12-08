"""Audit writers (Tasks 2.09, 3.06). Callers pass ids and codes only."""

from audit.models import AuditEvent, AuthorizationAuditEvent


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
