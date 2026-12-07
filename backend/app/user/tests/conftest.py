"""Fixtures for the `user` app tests (Tasks 2.02 to 2.07).

Shared client fixtures (`api`, `csrf_api`, the throttle-cache reset) live in the
root conftest.py. Helper functions and constants are in helpers.py.
"""

import pytest
from django.contrib.auth import get_user_model

from user.tests.helpers import EMAIL, PASSWORD


@pytest.fixture
def user(db):
    """A known active account to log in with."""
    return get_user_model().objects.create_user(email=EMAIL, password=PASSWORD)
