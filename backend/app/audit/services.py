"""Audit writer (Task 2.09). Callers pass ids and codes only."""

from audit.models import AuditEvent


def record_event(*, event_type, outcome, user=None, reason=""):
    """Write one audit row and return it. The caller never passes a credential or message body."""
    return AuditEvent.objects.create(
        event_type=event_type,
        outcome=outcome,
        user=user,
        reason=reason,
    )
