"""Session middleware for the Task 2.03 absolute lifetime.

Django has no absolute session cap. This middleware ends an authenticated
session older than SESSION_ABSOLUTE_AGE since login, even when the session is
still active. It fails closed: an authenticated session with no login time is
ended too.
"""

from django.conf import settings
from django.contrib.auth.models import AnonymousUser
from django.utils import timezone

from user.services import SESSION_LOGIN_AT_KEY


class SessionAbsoluteLifetimeMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated and self._expired(request):
            request.session.flush()
            request.user = AnonymousUser()
        return self.get_response(request)

    @staticmethod
    def _expired(request):
        login_at = request.session.get(SESSION_LOGIN_AT_KEY)
        if login_at is None:
            return True
        age = timezone.now().timestamp() - login_at
        return age > settings.SESSION_ABSOLUTE_AGE
