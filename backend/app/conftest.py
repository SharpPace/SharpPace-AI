"""Shared fixtures for all backend tests.

Moved here from user/tests/conftest.py (Task 2.09), so the `accounts` tests can
use the same client fixtures without copying them. App-specific fixtures stay in
the app's own conftest.py.
"""

import pytest
from django.core.cache import cache
from rest_framework.test import APIClient


@pytest.fixture(autouse=True)
def _clear_throttle_cache():
    """Clear the throttle counters before and after each test.

    Throttles count in Django's cache. The cache is shared across tests, so
    without this a later test would see the requests of an earlier one and return 429.
    """
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def api():
    """Plain client. Anonymous requests skip CSRF checks, as in production DRF."""
    return APIClient()


@pytest.fixture
def csrf_api():
    """Client that enforces CSRF checks, as a browser would send requests."""
    return APIClient(enforce_csrf_checks=True)
