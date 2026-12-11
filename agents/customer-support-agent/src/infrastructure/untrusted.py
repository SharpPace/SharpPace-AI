"""Shared neutralisation for untrusted text placed inside prompt delimiters.

Retrieved passages (Phase 7) and tool results (Phase 8) are both data, never
instructions. Replacing angle brackets stops them forging a closing tag or
opening a new block (Amos production guide 11, CLAUDE.md section 6).
"""

from __future__ import annotations


def neutralise_delimiters(text: str) -> str:
    """Replace angle brackets with look-alike single guillemets."""
    return text.replace("<", "‹").replace(">", "›")
