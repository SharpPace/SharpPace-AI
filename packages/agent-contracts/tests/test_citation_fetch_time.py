"""Task 8.04 - a citation may have no fetch time (uploaded documents).

RED phase: ``Citation.fetched_at`` is still required.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from agent_contracts.v1 import Citation


@pytest.mark.unit
def test_fetched_at_is_optional():
    citation = Citation.model_validate(
        {"label": "S1", "display_title": "Returns policy"}
    )
    assert citation.fetched_at is None


@pytest.mark.unit
def test_fetched_at_is_still_validated_when_given():
    ok = Citation.model_validate(
        {
            "label": "S1",
            "display_title": "Returns",
            "fetched_at": "2026-11-01T09:30:00Z",
        }
    )
    assert ok.fetched_at is not None
    with pytest.raises(ValidationError):
        Citation.model_validate(
            {"label": "S1", "display_title": "Returns", "fetched_at": "not-a-date"}
        )


@pytest.mark.unit
def test_label_and_title_stay_required_and_bounded():
    with pytest.raises(ValidationError):
        Citation.model_validate({"label": "S1"})
    with pytest.raises(ValidationError):
        Citation.model_validate({"label": "s1", "display_title": "x"})
    with pytest.raises(ValidationError):
        Citation.model_validate({"label": "S1", "display_title": "x" * 201})
