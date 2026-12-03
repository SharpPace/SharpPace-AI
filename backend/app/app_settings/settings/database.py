"""PostgreSQL connection settings, built from an environment mapping.

Pure function: it takes a mapping (os.environ from base.py) and returns the
Django DATABASES["default"] dict. It imports only Django exceptions, so the
settings package has no circular import.
"""

from django.core.exceptions import ImproperlyConfigured

CONN_MAX_AGE_SECONDS = 60


def _required(environ, name):
    value = environ.get(name, "")
    if not value:
        raise ImproperlyConfigured(f"Required environment variable {name} is not set or is empty.")
    return value


def database_settings(environ):
    return {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": environ.get("POSTGRES_DB", "sharppace"),
        "USER": environ.get("POSTGRES_USER", "sharppace"),
        "PASSWORD": _required(environ, "POSTGRES_PASSWORD"),
        "HOST": environ.get("POSTGRES_HOST", "localhost"),
        "PORT": environ.get("POSTGRES_PORT", "5432"),
        "CONN_MAX_AGE": CONN_MAX_AGE_SECONDS,
        "CONN_HEALTH_CHECKS": True,
        "ATOMIC_REQUESTS": False,
    }
