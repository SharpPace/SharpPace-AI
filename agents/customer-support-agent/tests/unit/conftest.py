"""Shared fixtures for the ingestion worker tests (Tasks 7.01, 7.09).

Importing the worker builds a Celery app, which reads AI_CELERY_BROKER_URL and
AI_INTERNAL_TOKEN. This module-scoped fixture sets them and imports lazily, so
collection never fails on a missing broker. No broker connection is made.
"""

from __future__ import annotations

import os

import pytest


@pytest.fixture(scope="module")
def worker_mod():
    from src.infrastructure.config import get_settings

    required = {
        "AI_INTERNAL_TOKEN": "unit-token-0123456789abcdef",
        "AI_CELERY_BROKER_URL": "memory://",
        "AI_BEDROCK_MODEL_ID": "us.anthropic.claude-sonnet-test-v1:0",
        "AI_BEDROCK_REGION": "eu-west-2",
    }
    saved = {k: os.environ.get(k) for k in required}
    os.environ.update(required)
    get_settings.cache_clear()
    from src.modules.knowledge.ingestion import worker as w

    yield w

    for key, value in saved.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value
    get_settings.cache_clear()
