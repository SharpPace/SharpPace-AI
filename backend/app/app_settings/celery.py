"""Django-side Celery application (Task 5.06, 7.09; Option 1).

Hosts two kinds of work:
  * the Django beat sweepers (outbox re-dispatch, stale-job timeout) and
  * is the producer that sends ingestion/purge messages to the AI queue by name.

It does NOT import AI tasks. The AI worker (agents/customer-support-agent/src/.../ingestion/worker.py) is a
separate Celery app on the same broker that consumes the `knowledge_ingestion`
queue. Django consumes only its own `celery` default queue for the sweepers.
"""

from __future__ import annotations

import os

from celery import Celery
from celery.schedules import crontab

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "app_settings.settings.dev")

celery_app = Celery("sharppace_django")
# Pull CELERY_* settings from Django settings (CELERY_BROKER_URL, etc.).
celery_app.config_from_object("django.conf:settings", namespace="CELERY")
# Discover @celery_app.task in installed apps (knowledge.tasks).
celery_app.autodiscover_tasks()

celery_app.conf.beat_schedule = {
    "knowledge-outbox-sweep": {
        "task": "knowledge.django.outbox_sweep",
        "schedule": 60.0,
    },
    "knowledge-stale-job-sweep": {
        "task": "knowledge.django.stale_job_sweep",
        "schedule": 120.0,
    },
    "knowledge-nightly-reconcile-note": {
        # The reconcile itself is AI-side (reviewed §6.5); this Django entry only
        # exists if a Django-side daily audit is later wanted. Disabled by default.
        "task": "knowledge.django.outbox_sweep",
        "schedule": crontab(hour=3, minute=30),
        "options": {"expires": 300},
    },
}
