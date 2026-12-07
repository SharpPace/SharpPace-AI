"""Throttles for the `user` app (Task 2.03).
Decision L4: the login limit counts every attempt from one IP, whether or not
the caller has a session.
"""

from rest_framework.throttling import ScopedRateThrottle


class LoginRateThrottle(ScopedRateThrottle):
    """Key login attempts by IP only.
    ScopedRateThrottle keys anonymous requests by IP and authenticated requests
    by user id. After a successful login, the same client would get a fresh
    budget, so the 5-per-minute limit would not count all attempts. This class
    always keys by IP.
    """

    def get_cache_key(self, request, view):
        return self.cache_format % {
            "scope": self.scope,
            "ident": self.get_ident(request),
        }
