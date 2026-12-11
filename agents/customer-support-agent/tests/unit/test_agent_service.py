"""Task 6.08 — status mapping used by the agent execution lifecycle."""

from __future__ import annotations

import pytest

from src.modules.agent.service import _as_status


@pytest.mark.unit
@pytest.mark.parametrize("status", ["succeeded", "escalated", "failed"])
def test_known_statuses_map_to_themselves(status):
    """Each response status is accepted unchanged."""
    assert _as_status(status) == status


@pytest.mark.unit
@pytest.mark.security
@pytest.mark.parametrize("status", ["", "whatever", "SUCCEEDED"])
def test_unknown_status_is_rejected(status):
    """An unexpected status fails loudly instead of reaching the response."""
    with pytest.raises(ValueError, match="unknown execution status"):
        _as_status(status)
