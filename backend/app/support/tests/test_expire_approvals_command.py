"""Scheduled expiry of stale approval requests (Phase 9 completion) — RED first.

`python manage.py expire_stale_approvals` is the entry point a scheduler runs
(cron, ECS scheduled task, Compose job). It reports how many changed.
"""

from io import StringIO

import pytest
from django.apps import apps
from django.core.management import call_command
from django.utils import timezone


def _approval(org, *, expires_in_minutes, status="pending"):
    from core.tests.factories import make_conversation, make_membership

    model = apps.get_model("support", "ApprovalRequest")
    extra = {}
    if status != "pending":
        extra = {"decided_by": make_membership(org), "decided_at": timezone.now()}
    return model.objects.bulk_create(
        [
            model(
                organisation=org,
                conversation=make_conversation(org),
                tool_name="refund_order",
                operation_summary="Refund order",
                args_sha256="a" * 64,
                status=status,
                expires_at=timezone.now() + timezone.timedelta(minutes=expires_in_minutes),
                **extra,
            )
        ]
    )[0]


@pytest.mark.django_db
def test_overdue_pending_requests_expire_and_the_count_is_reported():
    from core.tests.factories import make_org

    org = make_org()
    overdue = _approval(org, expires_in_minutes=-5)
    future = _approval(org, expires_in_minutes=60)
    decided = _approval(org, expires_in_minutes=-5, status="approved")
    out = StringIO()
    call_command("expire_stale_approvals", stdout=out)
    for row in (overdue, future, decided):
        row.refresh_from_db()
    assert (overdue.status, future.status, decided.status) == ("expired", "pending", "approved")
    assert "1" in out.getvalue()


@pytest.mark.django_db
def test_running_it_again_changes_nothing():
    from core.tests.factories import make_org

    _approval(make_org(), expires_in_minutes=-5)
    call_command("expire_stale_approvals", stdout=StringIO())
    out = StringIO()
    call_command("expire_stale_approvals", stdout=out)
    assert "0" in out.getvalue()
