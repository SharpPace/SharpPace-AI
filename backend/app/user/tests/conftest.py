"""Shared fixtures for the `user` app tests (Tasks 2.02 to 2.04).

Helper functions and constants are in helpers.py.
"""

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from rest_framework.test import APIClient

from user.tests.helpers import EMAIL, PASSWORD


@pytest.fixture(autouse=True)
def _clear_throttle_cache():
    """Clear the login counter before and after each test.

    The throttle counts in Django's cache. The cache is shared across tests, so
    without this a later test would see the logins of an earlier one and return 429.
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


@pytest.fixture
def user(db):
    """A known active account to log in with."""
    return get_user_model().objects.create_user(email=EMAIL, password=PASSWORD)
