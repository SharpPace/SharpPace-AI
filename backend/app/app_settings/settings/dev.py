"""Local development settings. Never used in production."""

from app_settings.settings.base import *  # noqa: F403

DEBUG = env_bool("DJANGO_DEBUG", default=True)  # noqa: F405
SWAGGER_ENABLED = True

# Mail goes to Mailpit (Phase 0, section 7a). Nothing reaches a real inbox.
# EMAIL_HOST is "mailpit" when the Django container talks to Compose, and "localhost" on the host.
EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
EMAIL_HOST = env_str("EMAIL_HOST", "localhost")  # noqa: F405
EMAIL_PORT = int(env_str("EMAIL_PORT", "1025"))  # noqa: F405
EMAIL_HOST_USER = ""
EMAIL_HOST_PASSWORD = ""
EMAIL_USE_TLS = False
EMAIL_USE_SSL = False

MEDIA_ROOT = BASE_DIR / "media"
