"""Tests for the `wait_for_db` management command (used by docker-compose start-up).

The command polls the default connection once a second until it connects. The
connection and `time.sleep` are patched, so no real database or wait is needed.
Only OperationalError is retried; any other error must propagate.
"""

from io import StringIO
from unittest.mock import MagicMock, patch

import pytest
from django.core.management import call_command
from django.db.utils import OperationalError

COMMAND = "core.management.commands.wait_for_db"


def _run_command():
    out = StringIO()
    call_command("wait_for_db", stdout=out)
    return out.getvalue()


def test_returns_at_once_when_database_is_ready():
    conn = MagicMock()
    with (
        patch(f"{COMMAND}.connections") as connections,
        patch(f"{COMMAND}.time.sleep") as sleep,
    ):
        connections.__getitem__.return_value = conn
        output = _run_command()

    conn.ensure_connection.assert_called_once()
    sleep.assert_not_called()
    assert "Database ready!" in output


def test_retries_once_a_second_until_database_connects():
    conn = MagicMock()
    conn.ensure_connection.side_effect = [
        OperationalError("down"),
        OperationalError("down"),
        None,
    ]
    with (
        patch(f"{COMMAND}.connections") as connections,
        patch(f"{COMMAND}.time.sleep") as sleep,
    ):
        connections.__getitem__.return_value = conn
        output = _run_command()

    assert conn.ensure_connection.call_count == 3
    assert [c.args for c in sleep.call_args_list] == [(1,), (1,)]
    assert output.count("Database unavailable, waiting 1 second...") == 2
    assert "Database ready!" in output


def test_non_connection_error_is_not_retried():
    conn = MagicMock()
    conn.ensure_connection.side_effect = [OperationalError("down"), RuntimeError("bad config")]
    with (
        patch(f"{COMMAND}.connections") as connections,
        patch(f"{COMMAND}.time.sleep") as sleep,
    ):
        connections.__getitem__.return_value = conn
        with pytest.raises(RuntimeError, match="bad config"):
            _run_command()

    assert conn.ensure_connection.call_count == 2
    sleep.assert_called_once_with(1)
