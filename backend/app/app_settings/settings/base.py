"""Base settings shared by every environment.

Holds no secrets and no environment-specific flags. Environment modules
(dev, test, prod) import this module and override only what they need.
"""

import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

from app_settings.settings.database import database_settings

BASE_DIR = Path(__file__).resolve().parents[2]  # backend/app


def env_str(name, default=None):
    value = os.environ.get(name, default)
    if value is None:
        raise ImproperlyConfigured(f"Required environment variable {name} is not set.")
    return value


def env_bool(name, default=False):
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def env_list(name, default=""):
    return [item.strip() for item in os.environ.get(name, default).split(",") if item.strip()]


SECRET_KEY = env_str("DJANGO_SECRET_KEY")
DEBUG = False
ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS")
SWAGGER_ENABLED = False
SESSION_ENGINE = "django.contrib.sessions.backends.db"
SESSION_COOKIE_AGE = 60 * 30  # idle timeout: 30 minutes
SESSION_SAVE_EVERY_REQUEST = True  # each request renews the idle window
SESSION_EXPIRE_AT_BROWSER_CLOSE = False
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_HTTPONLY = False
SESSION_ABSOLUTE_AGE = 60 * 60 * 24 * 14  # 14 days from login; enforced by user.middleware
KNOWLEDGE_DOMAIN_CHECK_TIMEOUT_S = int(env_str("KNOWLEDGE_DOMAIN_CHECK_TIMEOUT_S", "15"))

# Task 2.05 password reset
FRONTEND_URL = env_str("FRONTEND_URL", "http://localhost:5173")  # reset links point here (O3)
DEFAULT_FROM_EMAIL = env_str(
    "DJANGO_DEFAULT_FROM_EMAIL", "no-reply@localhost"
)  # set in production (O3)
GOOGLE_CLIENT_ID = env_str(
    "GOOGLE_CLIENT_ID", ""
)  # OAuth client id for ID-token checks; configuration, not a secret (G4)
PASSWORD_RESET_TIMEOUT = 60 * 60  # reset link valid for one hour (P5, open decision O2)
EMAIL_VERIFICATION_TIMEOUT = 60 * 60 * 24  # verification link valid for 24 hours (V4)

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "drf_spectacular",
    "core",
    "user",
    "accounts",
    "audit",
    "organisations",
    "permissions",
    "agents",
    "knowledge",
    "integrations",
    "conversations",
    "support",
]

MIDDLEWARE = [
    "core.observability.RequestIdMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "user.middleware.SessionAbsoluteLifetimeMiddleware",
    "organisations.middleware.TenantResolutionMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "app_settings.urls"
WSGI_APPLICATION = "app_settings.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

DATABASES = {
    "default": database_settings(os.environ),
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-gb"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}


STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

REST_FRAMEWORK = {
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework.authentication.SessionAuthentication"],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "EXCEPTION_HANDLER": "core.exceptions.custom_exception_handler",
    "DEFAULT_PAGINATION_CLASS": "core.pagination.StandardPagination",
    "DEFAULT_THROTTLE_RATES": {
        "login": "5/min",  # Task 2.03; per IP, per process (see decision L4)
        "password_change": "5/min",  # Task 2.05 (P3); per user
        "password_reset": "5/min",  # Task 2.05 (P3); per IP, per process
        "password_reset_confirm": "5/min",  # Task 2.05 (P3); per IP, per process
        "email_verify": "5/min",  # Task 2.06 (V6); per IP, per process
        "email_verification_resend": "3/min",  # Task 2.06 (V5); per user
        "tenant_write": "60/min",  # Task 5.12 (O-5); per user per tenant
    },
}

SPECTACULAR_SETTINGS = {
    "TITLE": "SharpPace API",
    "VERSION": "0.1.0",
}

LOG_LEVEL = os.environ.get("DJANGO_LOG_LEVEL", "INFO").upper()
LOGGING_FORMAT = os.environ.get("LOG_FORMAT", "json").lower()

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {
        "request_context": {"()": "core.observability.RequestContextFilter"},
    },
    "formatters": {
        "json": {"()": "core.observability.JsonFormatter"},
        "text": {
            "format": "%(asctime)s %(levelname)s %(name)s [%(request_id)s] %(message)s",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": LOGGING_FORMAT,
            "filters": ["request_context"],
        },
    },
    "root": {"handlers": ["console"], "level": LOG_LEVEL},
}

AUTH_USER_MODEL = "user.User"

# --- Knowledge & ingestion (Phase 7, Task 5.06 / 7.09) ---

# Celery (Option 1). Broker is Redis; no result backend (fire-and-forget + outbox).
CELERY_BROKER_URL = env_str("CELERY_BROKER_URL", "redis://redis:6379/0")
CELERY_RESULT_BACKEND = None
CELERY_TASK_ACKS_LATE = True
CELERY_TASK_REJECT_ON_WORKER_LOST = True
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
CELERY_WORKER_MAX_TASKS_PER_CHILD = 50
CELERY_TASK_DEFAULT_QUEUE = "celery"  # Django sweepers only
CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = True

# Which dispatcher sends ingestion messages to the AI queue (overridden in tests).
KNOWLEDGE_INGESTION_DISPATCHER = env_str(
    "KNOWLEDGE_INGESTION_DISPATCHER", "knowledge.dispatch.CeleryDispatcher"
)

# Internal signed callback (Option A — Phase 6 canonical string + Redis nonce).
AI_INTERNAL_TOKEN = env_str(
    "AI_INTERNAL_TOKEN", ""
)  # shared HMAC secret; '' disables internal routes
KNOWLEDGE_NONCE_REDIS_URL = env_str("KNOWLEDGE_NONCE_REDIS_URL", "redis://redis:6379/1")
KNOWLEDGE_INTERNAL_MAX_AGE_SECONDS = int(env_str("KNOWLEDGE_INTERNAL_MAX_AGE_SECONDS", "30"))

# Hop 1: Django -> Platform Planner (Task 9.02). Keys come from the secrets manager.
PLANNER_CLIENT = env_str("PLANNER_CLIENT", "conversations.planner_client.HttpPlannerClient")
PLANNER_BASE_URL = env_str("PLANNER_BASE_URL", "")
PLANNER_KEY_ID = env_str("PLANNER_KEY_ID", "")
PLANNER_SIGNING_KEY = env_str("PLANNER_SIGNING_KEY", "")
PLANNER_TIMEOUT_S = int(env_str("PLANNER_TIMEOUT_S", "30"))

# Public widget (Task 9.05). Limits are (requests, window in seconds).
WIDGET_SESSION_TTL_S = int(env_str("WIDGET_SESSION_TTL_S", str(24 * 3600)))
WIDGET_MAX_MESSAGE_CHARACTERS = 4000
WIDGET_MAX_TURNS = int(env_str("WIDGET_MAX_TURNS", "100"))
# Number of reverse proxies we run in front of Django; X-Forwarded-For is trusted only that
# deep (0 = ignore the header). Set it per environment, never from request data.
WIDGET_TRUSTED_PROXY_COUNT = int(os.environ.get("WIDGET_TRUSTED_PROXY_COUNT", "0"))
WIDGET_RATE_LIMITS = {
    "ip": (30, 60),
    "session": (20, 60),
    "org": (300, 60),
}

# Rate-limit counters live in the Django cache. Set CACHE_REDIS_URL so every worker shares them.
_CACHE_REDIS_URL = env_str("CACHE_REDIS_URL", "")
CACHES = {
    "default": (
        {"BACKEND": "django.core.cache.backends.redis.RedisCache", "LOCATION": _CACHE_REDIS_URL}
        if _CACHE_REDIS_URL
        else {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}
    )
}

# Most tickets the AI agent may create per organisation per hour (Task 5.09).
AGENT_TICKET_HOURLY_CAP = int(env_str("AGENT_TICKET_HOURLY_CAP", "60"))

# Object storage for uploaded documents and manual content (django-storages / S3).
# dev/test use the local filesystem; prod overrides STORAGES to S3 (see prod.py).
KNOWLEDGE_STORAGE_PREFIX = "knowledge"

# Quotas and limits (server-authoritative; UI mirrors for display only).
KNOWLEDGE_MAX_KBS_PER_ORG = int(env_str("KNOWLEDGE_MAX_KBS_PER_ORG", "20"))
KNOWLEDGE_MAX_SOURCES_PER_KB = int(env_str("KNOWLEDGE_MAX_SOURCES_PER_KB", "100"))
KNOWLEDGE_MAX_DOCS_PER_KB = int(env_str("KNOWLEDGE_MAX_DOCS_PER_KB", "100"))
KNOWLEDGE_MAX_UPLOAD_BYTES = int(env_str("KNOWLEDGE_MAX_UPLOAD_BYTES", str(10 * 1024 * 1024)))
KNOWLEDGE_ALLOWED_UPLOAD_TYPES = [
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "text/plain",
]
KNOWLEDGE_REFRESH_COOLDOWN_SECONDS = int(env_str("KNOWLEDGE_REFRESH_COOLDOWN_SECONDS", "180"))
KNOWLEDGE_MAX_CONCURRENT_INGESTIONS_PER_ORG = int(
    env_str("KNOWLEDGE_MAX_CONCURRENT_INGESTIONS_PER_ORG", "2")
)
KNOWLEDGE_STALE_JOB_TIMEOUT_SECONDS = int(env_str("KNOWLEDGE_STALE_JOB_TIMEOUT_SECONDS", "900"))
KNOWLEDGE_FILE_GRACE_HOURS = int(env_str("KNOWLEDGE_FILE_GRACE_HOURS", "24"))
KNOWLEDGE_EMBED_TOKEN_BUDGET_PER_ORG_PER_DAY = int(
    env_str("KNOWLEDGE_EMBED_TOKEN_BUDGET_PER_ORG_PER_DAY", "500000")
)
AI_SERVICE_BASE_URL = env_str("AI_SERVICE_BASE_URL", "http://customer-support-agent:8001")

# Integration credentials (Task 8.11). The database stores only an opaque reference; the
# secret itself lives in the secret store. "memory" is for local development and tests only
# and is refused in production settings.
CREDENTIAL_STORE_BACKEND = env_str("CREDENTIAL_STORE_BACKEND", "memory")
CREDENTIAL_STORE_PREFIX = env_str("CREDENTIAL_STORE_PREFIX", "sharppace/dev/integrations")
CREDENTIAL_STORE_REGION = os.environ.get("CREDENTIAL_STORE_REGION", "")
