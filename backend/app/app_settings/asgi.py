"""ASGI entry point. Defaults to production settings; deployments set the variable explicitly."""

import os

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "app_settings.settings.prod")

application = get_asgi_application()
