"""Shared throttle classes (Task 5.12).

`TenantWriteThrottle` limits unsafe requests per user per tenant. Safe methods are never
throttled. The rate comes from REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]["tenant_write"].
"""

from rest_framework.permissions import SAFE_METHODS
from rest_framework.throttling import SimpleRateThrottle


class TenantWriteThrottle(SimpleRateThrottle):
    scope = "tenant_write"

    def get_cache_key(self, request, view):
        if request.method in SAFE_METHODS:
            return None
        membership = getattr(request, "membership", None)
        ident = membership.public_id if membership is not None else self.get_ident(request)
        return self.cache_format % {"scope": self.scope, "ident": ident}


TENANT_WRITE_THROTTLES = [TenantWriteThrottle]
