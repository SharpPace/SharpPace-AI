"""Node names and escalation marker constants (Tasks 6.05, 7.06/7.08)."""

from __future__ import annotations

PREPARE = "prepare"
RETRIEVE = "retrieve"
GENERATE = "generate"
VALIDATE = "validate"
DECIDE_ESCALATION = "decide_escalation"
ESCALATE = "escalate"
TOOLS = "tools"

ESCALATE_PREFIX = "ESCALATE:"
CITATION_PATTERN = r"\[S(\d+)\]"  # matches [S1], [S2], ...
