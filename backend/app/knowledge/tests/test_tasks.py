"""Task 5.06 / 7.09 — Celery beat sweepers and the transactional outbox.

Covers the K.9 `test_tasks.py` rows (section 5.3): the outbox sweeper
re-dispatches jobs whose on-commit dispatch was lost (`dispatched_at IS NULL`,
older than the 90s grace window) and stamps them; the stale-job sweeper fails
jobs whose heartbeat is older than the timeout and resets the source. Fresh jobs
are left alone.

7.09 adds: a job already stamped is never re-sent (no double ingestion), a
completed job is never re-sent, and a dispatch that raises leaves the job
unstamped so the sweeper recovers it.

These tests pass against the incorporated code. They are the regression guard
for the outbox behaviour that the refresh workflow depends on.
"""

import pytest
from django.test import override_settings
from django.utils import timezone

from knowledge import services, tasks
from knowledge.models import KnowledgeBase, KnowledgeIngestionJob, KnowledgeSource
from knowledge.tests.helpers import make_org


class _DispatcherSpy:
    def __init__(self):
        self.sent = []

    def dispatch(self, message):
        self.sent.append(message)


def _source(org, name="Refund rules", refresh_status="queued"):
    kb = KnowledgeBase.objects.create(organisation=org, name=f"KB for {name}")
    return KnowledgeSource.objects.create(
        organisation=org,
        knowledge_base=kb,
        source_type="manual",
        name=name,
        refresh_status=refresh_status,
    )


def _job(org, source, **overrides):
    job = KnowledgeIngestionJob.objects.create(organisation=org, source=source)
    if overrides:
        KnowledgeIngestionJob.objects.filter(pk=job.pk).update(**overrides)
        job.refresh_from_db()
    return job


@pytest.mark.django_db
def test_outbox_sweep_redispatches_a_lost_job(monkeypatch):
    spy = _DispatcherSpy()
    monkeypatch.setattr("knowledge.dispatch.get_dispatcher", lambda: spy)
    org = make_org()
    source = _source(org)
    old = timezone.now() - timezone.timedelta(seconds=300)
    job = _job(org, source, dispatched_at=None, created_at=old)

    count = tasks.outbox_sweep()

    job.refresh_from_db()
    assert count == 1
    assert len(spy.sent) == 1
    assert spy.sent[0]["job_id"] == str(job.public_id)
    assert job.dispatched_at is not None


@pytest.mark.django_db
def test_outbox_sweep_ignores_a_recent_undispatched_job(monkeypatch):
    spy = _DispatcherSpy()
    monkeypatch.setattr("knowledge.dispatch.get_dispatcher", lambda: spy)
    org = make_org()
    source = _source(org)
    _job(org, source, dispatched_at=None)  # created just now, inside the grace window

    count = tasks.outbox_sweep()

    assert count == 0
    assert spy.sent == []


@pytest.mark.django_db
@override_settings(KNOWLEDGE_STALE_JOB_TIMEOUT_SECONDS=900)
def test_stale_job_sweep_fails_timed_out_jobs_and_resets_source():
    org = make_org()
    source = _source(org, refresh_status="processing")
    old = timezone.now() - timezone.timedelta(seconds=1000)
    job = _job(org, source, last_heartbeat_at=old)

    count = tasks.stale_job_sweep()

    job.refresh_from_db()
    source.refresh_from_db()
    assert count == 1
    assert job.completed_at is not None
    assert job.failure_reason == "worker_timeout"
    assert source.refresh_status == "failed"


@pytest.mark.django_db
@override_settings(KNOWLEDGE_STALE_JOB_TIMEOUT_SECONDS=900)
def test_stale_job_sweep_leaves_a_fresh_job_alone():
    org = make_org()
    source = _source(org, refresh_status="processing")
    _job(org, source, last_heartbeat_at=timezone.now())

    count = tasks.stale_job_sweep()

    assert count == 0


@pytest.mark.django_db
def test_outbox_sweep_does_not_resend_a_job_already_stamped(monkeypatch):
    spy = _DispatcherSpy()
    monkeypatch.setattr("knowledge.dispatch.get_dispatcher", lambda: spy)
    org = make_org()
    source = _source(org)
    old = timezone.now() - timezone.timedelta(seconds=300)
    _job(org, source, dispatched_at=timezone.now(), created_at=old)

    count = tasks.outbox_sweep()

    assert count == 0
    assert spy.sent == []  # the happy path already dispatched it: no double ingestion


@pytest.mark.django_db
def test_outbox_sweep_ignores_a_completed_job(monkeypatch):
    spy = _DispatcherSpy()
    monkeypatch.setattr("knowledge.dispatch.get_dispatcher", lambda: spy)
    org = make_org()
    source = _source(org)
    old = timezone.now() - timezone.timedelta(seconds=300)
    _job(org, source, dispatched_at=None, completed_at=timezone.now(), created_at=old)

    count = tasks.outbox_sweep()

    assert count == 0
    assert spy.sent == []


@pytest.mark.django_db
def test_failed_dispatch_leaves_the_job_unstamped_for_the_sweeper(monkeypatch):
    class _BrokenDispatcher:
        def dispatch(self, message):
            raise ConnectionError("broker unreachable")

    monkeypatch.setattr("knowledge.services.get_dispatcher", lambda: _BrokenDispatcher())
    org = make_org()
    source = _source(org)
    job = _job(org, source, dispatched_at=None)
    message = {"job_id": str(job.public_id)}

    with pytest.raises(ConnectionError):
        services._dispatch_and_mark(job.pk, message)

    job.refresh_from_db()
    assert job.dispatched_at is None  # the outbox sweeper will pick it up
