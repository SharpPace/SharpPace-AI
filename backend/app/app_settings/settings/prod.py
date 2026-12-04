"""Production settings. Secrets come from the environment or the secrets manager only."""

from app_settings.settings.base import *  # noqa: F403

DEBUG = False
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_CONTENT_TYPE_NOSNIFF = True
SWAGGER_ENABLED = False
