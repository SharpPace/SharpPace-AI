"""Task 7.04 defect: the hard wrap must make progress and keep every piece in bounds
(RED).

Written before the fix (CLAUDE.md section 4, step 4). Found by owner review of 7.04:
`_hard_wrap` emits a piece once its estimate reaches the bound, so the last word can
push the piece past it. `add_unit` then sees an over-ceiling piece, wraps it again,
and gets the same piece back, so it recurses until Python raises RecursionError.

Expected RED reasons before the fix:
- the two chunker tests raise RecursionError (or fail on the bound);
- test_hard_wrap_never_emits_a_piece_over_the_bound fails: a piece is over the bound.
The no-words-lost test passes today and must keep passing after the fix (guard).

Owner-applied fix (not in this change): split on whitespace while the estimate stays
within the bound, and split a single over-long word by characters at the bound.
"""

from src.modules.knowledge.ingestion.chunk import (
    MAX_CHUNK_TOKENS,
    _estimate_tokens,
    _hard_wrap,
    chunk_document,
)
from src.modules.knowledge.ingestion.schemas import ExtractedDocument


def test_a_unit_with_no_boundaries_above_the_ceiling_is_chunked_without_recursion():
    chunks = chunk_document(ExtractedDocument(text="word " * 40_000), citation_base={})

    assert len(chunks) >= 2
    assert all(chunk.token_count <= MAX_CHUNK_TOKENS for chunk in chunks)


def test_a_single_word_above_the_ceiling_is_split_so_every_chunk_fits():
    chunks = chunk_document(ExtractedDocument(text="a" * 40_000), citation_base={})

    assert len(chunks) >= 2
    assert all(chunk.token_count <= MAX_CHUNK_TOKENS for chunk in chunks)


def test_hard_wrap_never_emits_a_piece_over_the_bound():
    pieces = _hard_wrap("word " * 4_000, 100)

    assert pieces
    assert all(_estimate_tokens(piece) <= 100 for piece in pieces)


def test_hard_wrap_loses_no_words():
    text = " ".join(f"w{i}" for i in range(4_000))

    pieces = _hard_wrap(text, 100)

    assert " ".join(pieces).split() == text.split()
