"""Task 3.06 — core.audit bridge tests (A10, PW2).

Added beyond the table in the consolidated proposal, because A10 requires the bridge
and the coverage gate needs it tested.

Written before the implementation (CLAUDE.md section 4, step 4). Until `core/audit.py`
exists, the import below fails with ImportError. That is the expected red state.

Decisions these tests encode (proposal in Markdown, awaiting project-owner
approval; the owner may change any of them, and the tests change with them):

- A10 / PW2: domain apps record authorization events through `core.audit`, never by
  importing the `audit` app. The bridge imports `audit.services` lazily, inside the
  function, and forwards its keyword arguments unchanged.
"""

import re
from pathlib import Path

import pytest

import core.audit as core_audit


@pytest.mark.unit
def test_bridge_has_no_module_level_import_of_audit():
    text = Path(core_audit.__file__).read_text(encoding="utf-8")
    # Column-0 only: the lazy import inside the function body is indented and allowed.
    assert re.search(r"^(from|import)\s+audit\b", text, re.MULTILINE) is None


@pytest.mark.unit
def test_bridge_forwards_keyword_arguments_to_the_audit_writer(monkeypatch):
    received = {}

    def fake_writer(**kwargs):
        received.update(kwargs)
        return "recorded"

    monkeypatch.setattr("audit.services.record_authorization_event", fake_writer)
    result = core_audit.record_authorization_event(
        event_type="role.assigned", target_type="membership", target_ref="abc"
    )
    assert result == "recorded"
    assert received == {
        "event_type": "role.assigned",
        "target_type": "membership",
        "target_ref": "abc",
    }
