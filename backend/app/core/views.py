"""Core views: health checks. Shared utilities live in core/constants.py,
core/exceptions.py, and core/pagination.py."""

from django.http import JsonResponse
from django.views.decorators.http import require_GET

from core.database import check_database


@require_GET
def health(request):  # noqa
    return JsonResponse({"status": "ok"})


@require_GET
def db_health(request):
    if check_database():
        return JsonResponse({"status": "ok", "database": "ok"})
    return JsonResponse({"status": "unavailable", "database": "unavailable"}, status=503)
