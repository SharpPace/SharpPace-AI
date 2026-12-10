"""Audit bridge (Task 3.06). Lazy-imports audit so domain apps never import audit."""


def record_authorization_event(**kwargs):
    from audit.services import record_authorization_event as _record  # noqa: PLC0415

    return _record(**kwargs)


def record_domain_event(**kwargs):
    from audit.services import record_domain_event as _record  # noqa: PLC0415

    return _record(**kwargs)
