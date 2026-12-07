"""Production settings. Secrets come from the environment or the secrets manager only."""

from app_settings.settings.base import *  # noqa: F403

DEBUG = False
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_CONTENT_TYPE_NOSNIFF = True
SWAGGER_ENABLED = False

# Production mail: SendGrid SMTP relay (decision E4). Django's SMTP backend is used,
# so no SendGrid Python package is needed. The API key comes from the environment,
# and a missing key fails at startup. The username is the literal string "apikey".
EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
EMAIL_HOST = "smtp.sendgrid.net"
EMAIL_PORT = 587
EMAIL_USE_TLS = True
EMAIL_HOST_USER = "apikey"
EMAIL_HOST_PASSWORD = env_str("SENDGRID_API_KEY")  # noqa: F405
