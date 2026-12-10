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
