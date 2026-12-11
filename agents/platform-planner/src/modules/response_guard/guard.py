"""Platform response guard: deterministic checks before a reply goes back to Django.

Blocked output is replaced by a safe escalation. The blocked text is never returned and
never logged. Truncation is not used: cutting an answer could drop its citations.
"""

from __future__ import annotations

import re

from agent_contracts.response_safety import find_violation
from agent_contracts.v1 import AgentResponse

BLOCKED_REASON = "response_blocked"

_BLOCK_PATTERNS = (
    re.compile(r"ESCALATE:"),
    re.compile(r"<\s*/?\s*source", re.IGNORECASE),
    re.compile(r"<\s*/?\s*script", re.IGNORECASE),
    re.compile(r"Traceback \(most recent call last\)"),
    re.compile(r"Bearer\s+[A-Za-z0-9._~+/=-]{8,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"X-SharpPace-", re.IGNORECASE),
    re.compile(r"system prompt", re.IGNORECASE),
)
_CITATION_LABEL = re.compile(r"\[(S[1-9][0-9]{0,2})\]")


def _violates(answer: str, response: AgentResponse, max_characters: int) -> bool:
    if len(answer) > max_characters:
        return True
    if any(pattern.search(answer) for pattern in _BLOCK_PATTERNS):
        return True
    # Shared with the agent: no promised refunds or false human-action claims.
    if find_violation(answer) is not None:
        return True
    known = {citation.label for citation in response.citations}
    return any(label not in known for label in _CITATION_LABEL.findall(answer))


def apply_platform_guard(
    response: AgentResponse, *, max_response_characters: int
) -> AgentResponse:
    if response.answer is None or not _violates(
        response.answer, response, max_response_characters
    ):
        return response
    blocked = {
        **response.model_dump(mode="json"),
        "status": "escalated",
        "answer": None,
        "answer_status": None,
        "citations": [],
        "escalation_required": True,
        "escalation_reason": BLOCKED_REASON,
        "error_code": None,
    }
    return AgentResponse.model_validate(blocked)
