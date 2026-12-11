"""Task 5.06 / 7.09 — refresh_source service (RED).

Written before the code exists (CLAUDE.md section 4, step 4). Importing
`knowledge.services` chains to `knowledge.dispatch` → `app_settings.celery`,
none of which are incorporated yet, so this module fails to import until the
owner incorporates Appendix K (services/dispatch) and Appendix L.1 (the Django
Celery app). That ModuleNotFoundError is the expected red state.

Covers the K.9 `test_refresh.py` row: refresh creates a job, sets the source
QUEUED, dispatches on commit (transactional outbox, section 5.3); cooldown,
concurrency and archived-source refusals.

Host-side run (from the repo root): scripts/run-backend-tests.ps1 knowledge/tests/test_refresh.py
"""

import pytest
from django.test import override_settings

from knowledge import services
from knowledge.models import KnowledgeBase, KnowledgeIngestionJob, KnowledgeSource
from knowledge.tests.helpers import make_org


class _DispatcherSpy:
    def __init__(self):
        self.sent = []

    def dispatch(self, message):
        self.sent.append(message)


@pytest.fixture
def spy(monkeypatch):
    spy = _DispatcherSpy()
    monkeypatch.setattr("knowledge.services.get_dispatcher", lambda: spy)
    return spy


def _kb(org, name="Returns policy"):
    return KnowledgeBase.objects.create(organisation=org, name=name)


def _source(org, kb=None, name="Refund rules", status="active", refresh_status="never"):
    kb = kb or _kb(org, name=f"KB for {name}")
    return KnowledgeSource.objects.create(
        organisation=org,
        knowledge_base=kb,
        source_type="manual",
        name=name,
        status=status,
        refresh_status=refresh_status,
    )


@pytest.mark.django_db
def test_refresh_creates_job_queues_source_and_dispatches_on_commit(
    spy, django_capture_on_commit_callbacks
):
    org = make_org()
    source = _source(org)
    with django_capture_on_commit_callbacks(execute=True):
        job = services.refresh_source(source=source)

    source.refresh_from_db()
    job.refresh_from_db()
    assert source.refresh_status == "queued"
    assert job.processing_version == 1
    assert job.dispatched_at is not None
    assert len(spy.sent) == 1
    message = spy.sent[0]
    assert message["job_id"] == str(job.public_id)
    assert message["source_id"] == str(source.public_id)
    assert message["schema_version"] == 1


@pytest.mark.django_db
def test_refresh_while_in_progress_is_rejected():
    from core.exceptions import DomainConflictError

    org = make_org()
    source = _source(org, refresh_status="processing")
    with pytest.raises(DomainConflictError):
        services.refresh_source(source=source)


@pytest.mark.django_db
@override_settings(KNOWLEDGE_REFRESH_COOLDOWN_SECONDS=180)
def test_refresh_within_cooldown_is_rejected(spy, django_capture_on_commit_callbacks):
    from core.exceptions import DomainConflictError

    org = make_org()
    source = _source(org)
    with django_capture_on_commit_callbacks(execute=True):
        services.refresh_source(source=source)
    # Pretend the first run finished so the in-flight guard passes; the recent
    # job's created_at must still trip the cooldown.
    KnowledgeSource.objects.filter(pk=source.pk).update(refresh_status="succeeded")
    source.refresh_from_db()
    with pytest.raises(DomainConflictError):
        services.refresh_source(source=source)


@pytest.mark.django_db
@override_settings(
    KNOWLEDGE_REFRESH_COOLDOWN_SECONDS=0, KNOWLEDGE_MAX_CONCURRENT_INGESTIONS_PER_ORG=1
)
def test_refresh_over_concurrency_limit_is_rejected():
    from core.exceptions import DomainConflictError

    org = make_org()
    busy = _source(org, name="Busy", refresh_status="processing")
    KnowledgeIngestionJob.objects.create(organisation=org, source=busy)  # in flight
    fresh = _source(org, name="Fresh")
    with pytest.raises(DomainConflictError):
        services.refresh_source(source=fresh)


@pytest.mark.django_db
def test_refresh_archived_source_is_rejected():
    from core.exceptions import DomainValidationError

    org = make_org()
    source = _source(org, status="archived")
    with pytest.raises(DomainValidationError):
        services.refresh_source(source=source)
