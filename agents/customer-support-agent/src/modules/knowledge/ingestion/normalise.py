"""Text normalisation (Task 7.03).

Unicode NFC, control and zero-width characters stripped (defends hidden-
instruction injection, CLAUDE.md §6), runs of whitespace collapsed while single
newlines are preserved so the chunker can still see structure.
"""

from __future__ import annotations

import re
import unicodedata

# Control characters except tab (\x09) and newline (\x0a); plus zero-width and BOM.
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
_ZERO_WIDTH = re.compile(r"[​-‏  ﻿­]")
_SPACES = re.compile(r"[ \t]+")
_BLANK_LINES = re.compile(r"\n{3,}")


def normalise_text(text: str) -> str:
    if not text:
        return ""
    text = unicodedata.normalize("NFC", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _ZERO_WIDTH.sub("", text)
    text = _CONTROL.sub("", text)
    text = _SPACES.sub(" ", text)
    text = _BLANK_LINES.sub("\n\n", text)
    lines = [line.strip() for line in text.split("\n")]
    return "\n".join(lines).strip()
