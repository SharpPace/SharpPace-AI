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


STORAGES["default"] = {
    "BACKEND": "storages.backends.s3.S3Storage",
    "OPTIONS": {
        "bucket_name": env_str("KNOWLEDGE_S3_BUCKET"),
        "region_name": env_str("AWS_S3_REGION"),
        "default_acl": None,
        "querystring_auth": True,
        "file_overwrite": False,
        "signature_version": "s3v4",
    },
}

# Integration credentials live in AWS Secrets Manager in production (Task 8.11).
CREDENTIAL_STORE_BACKEND = "aws"
CREDENTIAL_STORE_PREFIX = env_str("CREDENTIAL_STORE_PREFIX", "sharppace/prod/integrations")  # noqa: F405
CREDENTIAL_STORE_REGION = os.environ.get("CREDENTIAL_STORE_REGION") or env_str("AWS_S3_REGION")  # noqa: F405
