"""Structure-aware chunking (Task 7.04, P7-OD6).

~600 target tokens, 15% overlap, never split mid-word, each chunk < 8,192
tokens. Tokens are estimated as len(text)//4 (P7-OD6); exact billing uses the
provider's returned token count elsewhere. heading_path is tracked from Markdown-
style headings when present; it is best-effort and may be empty for flat text.
"""

from __future__ import annotations

import re

from src.modules.knowledge.ingestion.schemas import Chunk, ExtractedDocument
from src.modules.knowledge.tokens import TOKEN_CHARS

MAX_CHUNK_TOKENS = 8_000  # below Titan's 8,192 ceiling
_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")


def _estimate_tokens(text: str) -> int:
    return max(1, len(text) // TOKEN_CHARS)


def _split_paragraphs(text: str) -> list[str]:
    return [block.strip() for block in text.split("\n\n") if block.strip()]


def _split_sentences(text: str) -> list[str]:
    # Split on sentence boundaries, keeping the delimiter; falls back to the
    # whole string. Never splits inside a word.
    parts = re.split(r"(?<=[.!?])\s+", text)
    return [p.strip() for p in parts if p.strip()] or [text]


def _hard_wrap(text: str, max_tokens: int) -> list[str]:
    """Split one over-long unit into pieces that each fit within max_tokens.

    Words are packed greedily while the piece stays within the bound. A single
    word longer than the bound is split by characters. Every piece is within the
    bound, so the caller never wraps a piece again: no recursion without progress.
    """
    max_chars = max_tokens * TOKEN_CHARS
    pieces: list[str] = []
    current = ""
    for word in text.split(" "):
        while len(word) > max_chars:
            if current:
                pieces.append(current)
                current = ""
            pieces.append(word[:max_chars])
            word = word[max_chars:]
        candidate = f"{current} {word}" if current else word
        if len(candidate) > max_chars:
            pieces.append(current)
            current = word
        else:
            current = candidate
    if current:
        pieces.append(current)
    return pieces


def chunk_document(
    document: ExtractedDocument,
    *,
    citation_base: dict,
    target_tokens: int = 600,
    overlap_ratio: float = 0.15,
) -> list[Chunk]:
    if target_tokens < 1:
        raise ValueError("target_tokens must be at least 1")
    if not 0.0 <= overlap_ratio < 1.0:
        raise ValueError("overlap_ratio must be in [0, 1)")

    overlap_tokens = int(target_tokens * overlap_ratio)
    chunks: list[Chunk] = []
    heading_path: list[str] = []
    buffer: list[str] = []
    buffer_tokens = 0
    index = 0
    dirty = False  # True once a real unit has been added since the last emit

    def flush() -> None:
        nonlocal buffer, buffer_tokens, index, dirty
        if not buffer:
            return
        content = "\n\n".join(buffer).strip()
        # Only emit when new content was added since the last flush; an
        # overlap-only buffer (the tail carried forward) must never become a chunk.
        if not (content and dirty):
            return
        citation = dict(citation_base)
        citation["heading_path"] = list(heading_path)
        citation["chunk_index"] = index
        chunks.append(
            Chunk(
                index=index,
                content=content,
                token_count=_estimate_tokens(content),
                citation=citation,
            )
        )
        index += 1
        dirty = False
        # Carry the tail of this chunk forward as overlap.
        if overlap_tokens:
            tail_words = content.split(" ")
            keep: list[str] = []
            while tail_words and _estimate_tokens(" ".join(keep)) < overlap_tokens:
                keep.insert(0, tail_words.pop())
            buffer = [" ".join(keep)] if keep else []
            buffer_tokens = _estimate_tokens(buffer[0]) if buffer else 0
        else:
            buffer, buffer_tokens = [], 0

    def add_unit(unit: str) -> None:
        nonlocal buffer, buffer_tokens, dirty
        unit_tokens = _estimate_tokens(unit)
        if unit_tokens > MAX_CHUNK_TOKENS:
            for piece in _hard_wrap(unit, MAX_CHUNK_TOKENS):
                add_unit(piece)
            return
        if buffer and buffer_tokens + unit_tokens > target_tokens:
            flush()
        if buffer and buffer_tokens + unit_tokens > MAX_CHUNK_TOKENS:
            # A carried-over overlap tail must not share a chunk with a unit that
            # would push the chunk past the ceiling; drop the tail instead.
            buffer, buffer_tokens = [], 0
        buffer.append(unit)
        buffer_tokens += unit_tokens
        dirty = True

    for paragraph in _split_paragraphs(document.text):
        heading = _HEADING.match(paragraph)
        if heading:
            flush()
            level = len(heading.group(1))
            title = heading.group(2).strip()
            del heading_path[level - 1 :]
            heading_path.append(title)
            continue
        if _estimate_tokens(paragraph) > target_tokens:
            for sentence in _split_sentences(paragraph):
                add_unit(sentence)
        else:
            add_unit(paragraph)

    flush()
    return chunks
