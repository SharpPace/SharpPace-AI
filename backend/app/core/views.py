"""Core views. Only the health check for Task 1.01;
shared utilities come in Task 1.02."""

from django.http import JsonResponse
from django.views.decorators.http import require_GET


@require_GET
def health(request):  # noqa
    return JsonResponse({"status": "ok"})
