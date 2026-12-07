"""Throttles for the `user` app (Tasks 2.03 to 2.05).

Decisions L4 (login) and P3 (password endpoints): counts are per IP address,
on every request, whether the caller has a session.
"""

from rest_framework.throttling import ScopedRateThrottle


class IpScopedRateThrottle(ScopedRateThrottle):
    """Key requests by IP only.

    ScopedRateThrottle keys anonymous requests by IP and authenticated requests
    by user id. For login and the anonymous reset endpoints, a successful request
    would then reset the budget, so the key is always the IP here.
    """

    def get_cache_key(self, request, view):
        return self.cache_format % {
            "scope": self.scope,
            "ident": self.get_ident(request),
        }


class LoginRateThrottle(IpScopedRateThrottle):
    """Login attempts from one IP (L4). Uses the `login` scope."""
