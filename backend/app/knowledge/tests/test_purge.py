"""Task 7.09 — purge of knowledge data across Django and the AI vector store.

Proposal §5.3 / §6.5 and the 7.09 row of the Phase 7 §9 test matrix (`test_purge.py`).

Tests in the first group describe behaviour that already exists and must stay
green: archiving and removing a source or knowledge base enqueues a purge on
commit only, a rolled-back archive enqueues nothing, and a purge message names
only the requesting organisation.

The second group describes purge behaviour that is not yet implemented:
document delete, organisation purge, and deleting stored files after
KNOWLEDGE_FILE_GRACE_HOURS. These tests fail until the owner incorporates them,
which is the expected red state. The purge task on the AI side is tested in
agents/customer-support-agent/tests/unit/test_purge_consumer.py.

Organisations are created through `helpers.make_org`, never by importing the
organisations app (core/tests/test_app_structure.py forbids cross-domain imports).
"""

import pytest
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.test import override_settings
from django.utils import timezone

from knowledge import services
from knowledge.models import KnowledgeBase, KnowledgeDocument, KnowledgeSource
from knowledge.tests.helpers import make_org

INGEST_QUEUE = "knowledge_ingestion"


class _TaskSpy:
    """Stands in for celery_app so we can see what purge messages would be sent."""

    def __init__(self):
        self.sent = []

    def send_task(self, name, kwargs=None, args=None, queue=None):
        self.sent.append({"name": name, "kwargs": kwargs or {}, "queue": queue})


@pytest.fixture
def task_spy(monkeypatch):
    spy = _TaskSpy()
    monkeypatch.setattr("knowledge.tasks.celery_app", spy)
    return spy


def _kb(org, name="Returns policy"):
    return KnowledgeBase.objects.create(organisation=org, name=name)


def _source(org, kb=None, name="Refund rules", status="active"):
    kb = kb or _kb(org, name=f"KB for {name}")
    return KnowledgeSource.objects.create(
        organisation=org,
        knowledge_base=kb,
        source_type="manual",
        name=name,
        status=status,
        refresh_status="never",
    )


def _document(org, source, file_name="policy.pdf", storage_key=""):
    return KnowledgeDocument.objects.create(
        organisation=org,
        source=source,
        file_name=file_name,
        content_sha256="c" * 64,
        storage_key=storage_key,
        processing_state="available",
    )


# --- Existing behaviour: enqueue on commit, never before, never on rollback -----


@pytest.mark.django_db
def test_removing_a_source_enqueues_a_source_purge_on_commit(
    task_spy, django_capture_on_commit_callbacks
):
    org = make_org()
    source = _source(org)

    with django_capture_on_commit_callbacks(execute=True):
        services.remove_source(source=source)

    assert len(task_spy.sent) == 1
    message = task_spy.sent[0]
    assert message["name"] == "knowledge.purge"
    assert message["queue"] == INGEST_QUEUE
    assert message["kwargs"]["scope"] == "source"
    assert message["kwargs"]["target_id"] == str(source.public_id)


@pytest.mark.django_db
def test_no_purge_is_sent_before_the_transaction_commits(
    task_spy, django_capture_on_commit_callbacks
):
    org = make_org()
    source = _source(org)

    with django_capture_on_commit_callbacks(execute=False) as callbacks:
        services.remove_source(source=source)

    assert len(callbacks) == 1  # the purge is queued for commit...
    assert task_spy.sent == []  # ...and nothing has been sent yet


@pytest.mark.django_db
def test_failed_archive_rolls_back_and_enqueues_nothing(
    task_spy, django_capture_on_commit_callbacks, monkeypatch
):
    org = make_org()
    source = _source(org)

    def _boom(*args, **kwargs):
        raise RuntimeError("audit store unavailable")

    monkeypatch.setattr(services, "_audit", _boom)
    with django_capture_on_commit_callbacks(execute=True):
        with pytest.raises(RuntimeError):
            services.remove_source(source=source)

    source.refresh_from_db()
    assert source.status == "active"  # archive rolled back
    assert task_spy.sent == []  # no purge for an archive that never happened


@pytest.mark.django_db
def test_archiving_a_knowledge_base_purges_each_active_source_only(
    task_spy, django_capture_on_commit_callbacks
):
    org = make_org()
    kb = _kb(org)
    active_a = _source(org, kb=kb, name="Refund rules")
    active_b = _source(org, kb=kb, name="Shipping rules")
    _source(org, kb=kb, name="Old policy", status="archived")

    with django_capture_on_commit_callbacks(execute=True):
        services.archive_knowledge_base(knowledge_base=kb)

    purged = sorted(m["kwargs"]["target_id"] for m in task_spy.sent)
    assert purged == sorted([str(active_a.public_id), str(active_b.public_id)])
    assert {m["kwargs"]["scope"] for m in task_spy.sent} == {"source"}


@pytest.mark.django_db
def test_purge_message_names_only_the_requesting_organisation(
    task_spy, django_capture_on_commit_callbacks
):
    org_a = make_org(name="Org A", slug="org-a")
    org_b = make_org(name="Org B", slug="org-b")
    source_a = _source(org_a, name="A rules")
    _source(org_b, name="B rules")

    with django_capture_on_commit_callbacks(execute=True):
        services.remove_source(source=source_a)

    assert len(task_spy.sent) == 1
    assert task_spy.sent[0]["kwargs"]["organisation_id"] == str(org_a.public_id)


# --- Not yet implemented: document delete, org purge, file expiry -----------------


@pytest.mark.django_db
def test_deleting_a_document_marks_it_deleted_and_enqueues_a_document_purge(
    task_spy, django_capture_on_commit_callbacks
):
    org = make_org()
    source = _source(org)
    doc = _document(org, source)

    with django_capture_on_commit_callbacks(execute=True):
        services.delete_document(document=doc)

    doc.refresh_from_db()
    assert doc.processing_state == "deleted"
    assert len(task_spy.sent) == 1
    assert task_spy.sent[0]["kwargs"]["scope"] == "document"
    assert task_spy.sent[0]["kwargs"]["target_id"] == str(doc.public_id)


@pytest.mark.django_db
def test_purging_an_organisation_archives_its_knowledge_and_enqueues_org_purge(
    task_spy, django_capture_on_commit_callbacks
):
    org = make_org()
    kb = _kb(org)
    _source(org, kb=kb)

    with django_capture_on_commit_callbacks(execute=True):
        services.purge_organisation(organisation=org)

    kb.refresh_from_db()
    assert kb.status == "archived"
    scopes = [m["kwargs"]["scope"] for m in task_spy.sent]
    assert "organisation" in scopes
    org_message = next(m for m in task_spy.sent if m["kwargs"]["scope"] == "organisation")
    assert org_message["kwargs"]["organisation_id"] == str(org.public_id)


@pytest.mark.django_db
@override_settings(KNOWLEDGE_FILE_GRACE_HOURS=24)
def test_stored_file_is_deleted_once_its_grace_period_has_passed():
    org = make_org()
    source = _source(org)
    key = f"knowledge/{org.public_id}/expired-policy.pdf"
    default_storage.save(key, ContentFile(b"%PDF-1.4 expired"))
    doc = _document(org, source, storage_key=key)
    expired = timezone.now() - timezone.timedelta(hours=25)
    KnowledgeDocument.objects.filter(pk=doc.pk).update(
        processing_state="deleted", updated_at=expired
    )

    from knowledge import tasks  # noqa: PLC0415

    tasks.delete_expired_files()

    assert not default_storage.exists(key)


@pytest.mark.django_db
@override_settings(KNOWLEDGE_FILE_GRACE_HOURS=24)
def test_stored_file_inside_its_grace_period_is_kept():
    org = make_org()
    source = _source(org)
    key = f"knowledge/{org.public_id}/recent-policy.pdf"
    default_storage.save(key, ContentFile(b"%PDF-1.4 recent"))
    doc = _document(org, source, storage_key=key)
    recent = timezone.now() - timezone.timedelta(hours=1)
    KnowledgeDocument.objects.filter(pk=doc.pk).update(
        processing_state="deleted", updated_at=recent
    )

    from knowledge import tasks  # noqa: PLC0415

    tasks.delete_expired_files()

    assert default_storage.exists(key)
    default_storage.delete(key)  # tidy up: this test keeps the file on purpose
