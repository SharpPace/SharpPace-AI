"""Local development settings. Never used in production."""

from app_settings.settings.base import *  # noqa: F403

DEBUG = env_bool("DJANGO_DEBUG", default=True)  # noqa: F405
SWAGGER_ENABLED = True
