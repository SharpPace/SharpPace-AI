"""Database health check.

Returns a boolean. Never raises, and never logs or returns connection details
(host, user, password, or driver messages), so the caller cannot leak them.
"""

import logging

from django.db import DatabaseError, connection

logger = logging.getLogger(__name__)


def check_database():
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except DatabaseError:
        logger.error("Database health check failed")
        return False
    return True
