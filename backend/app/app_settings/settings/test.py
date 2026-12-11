"""Test settings. Contains no secrets; the key below is a fixed test value."""

import os

os.environ.setdefault("DJANGO_SECRET_KEY", "test-only-not-a-secret-key-0123456789abcdef")
os.environ.setdefault("DJANGO_ALLOWED_HOSTS", "testserver")
os.environ.setdefault("SENDGRID_API_KEY", "test-only-not-a-real-key")

from app_settings.settings.base import *  # noqa: E402, F403

DEBUG = False
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
SWAGGER_ENABLED = True

# Keep test dispatch local and prevent asynchronous tasks from running inline.
MEDIA_ROOT = BASE_DIR / "test-media"
KNOWLEDGE_INGESTION_DISPATCHER = "knowledge.dispatch.NullDispatcher"
CELERY_BROKER_URL = "memory://"
KNOWLEDGE_NONCE_REDIS_URL = "redis://127.0.0.1:6379/15"
CELERY_TASK_ALWAYS_EAGER = False
