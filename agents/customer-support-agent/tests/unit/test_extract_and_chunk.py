"""Tasks 7.03 & 7.04 — extraction, normalisation and chunking (Appendix G).

Extraction (7.03) detects type from the bytes, never from the declared MIME
(guide-06), treats every unusable file as terminal, and guards against resource
abuse (PDF page cap, DOCX ZIP-bomb). Normalisation strips control and zero-width
characters so hidden-instruction injection cannot survive into a chunk
(CLAUDE.md §6). Chunking (7.04, P7-OD6) targets ~600 tokens with overlap, keeps
every chunk below Titan's 8,192-token ceiling, tracks a Markdown heading path,
and never emits a chunk that is only carried-over overlap.

PDF and DOCX fixtures are built in-process with pypdf / python-docx, so no
on-disk sample files are needed.
"""

from __future__ import annotations

import io
import zipfile

import pytest

from src.modules.knowledge.ingestion import extract
from src.modules.knowledge.ingestion.chunk import MAX_CHUNK_TOKENS, chunk_document
from src.modules.knowledge.ingestion.errors import TerminalIngestionError
from src.modules.knowledge.ingestion.extract import (
    CorruptDocumentError,
    EncryptedDocumentError,
    UnsupportedContentError,
    extract_document,
)
from src.modules.knowledge.ingestion.normalise import normalise_text
from src.modules.knowledge.ingestion.schemas import ExtractedDocument

# --- fixtures: real document bytes -------------------------------------------


def _pdf_bytes(pages: int = 1, *, encrypt: str | None = None) -> bytes:
    from pypdf import PdfWriter

    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=72, height=72)
    if encrypt is not None:
        writer.encrypt(encrypt)
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def _docx_bytes(text: str) -> bytes:
    from docx import Document

    document = Document()
    document.add_paragraph(text)
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


# --- extraction: detection by content ----------------------------------------


@pytest.mark.unit
@pytest.mark.security
async def test_type_is_detected_from_bytes_not_declared_mime():
    """A declared MIME that disagrees with the bytes is ignored: content wins."""
    doc = await extract_document(
        b"just some plain text", declared_mime="application/pdf"
    )
    assert doc.text == "just some plain text"
    assert doc.page_count == 0


@pytest.mark.unit
@pytest.mark.security
async def test_pdf_detected_despite_text_mime():
    doc = await extract_document(_pdf_bytes(pages=1), declared_mime="text/plain")
    assert doc.page_count == 1


@pytest.mark.unit
async def test_empty_document_is_terminal():
    with pytest.raises(TerminalIngestionError):
        await extract_document(b"")


# --- extraction: PDF guards ---------------------------------------------------


@pytest.mark.unit
@pytest.mark.security
async def test_encrypted_pdf_is_terminal():
    with pytest.raises(EncryptedDocumentError):
        await extract_document(_pdf_bytes(pages=1, encrypt="secret"))


@pytest.mark.unit
@pytest.mark.security
async def test_pdf_page_cap_is_terminal(monkeypatch):
    monkeypatch.setattr(extract, "MAX_PDF_PAGES", 1)
    with pytest.raises(TerminalIngestionError):
        await extract_document(_pdf_bytes(pages=2))


# --- extraction: DOCX guards --------------------------------------------------


@pytest.mark.unit
async def test_valid_docx_extracts_text():
    doc = await extract_document(_docx_bytes("Hello world from a Word document"))
    assert "Hello world from a Word document" in doc.text


@pytest.mark.unit
@pytest.mark.security
async def test_docx_zip_bomb_cap_is_terminal(monkeypatch):
    """Uncompressed size over the cap is terminal before python-docx opens it."""
    monkeypatch.setattr(extract, "MAX_DOCX_UNCOMPRESSED_BYTES", 5)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("word/document.xml", b"<document/>" * 50)
    with pytest.raises(TerminalIngestionError):
        await extract_document(buffer.getvalue())


@pytest.mark.unit
@pytest.mark.security
async def test_zip_without_word_document_is_unsupported():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("notes.txt", b"not a word document")
    with pytest.raises(UnsupportedContentError):
        await extract_document(buffer.getvalue())


@pytest.mark.unit
async def test_corrupt_archive_is_terminal():
    with pytest.raises(CorruptDocumentError):
        await extract_document(b"PK\x03\x04 this is not a real zip archive")


# --- extraction: HTML and text ------------------------------------------------


@pytest.mark.unit
@pytest.mark.security
@pytest.mark.filterwarnings("ignore:The 'strip_cdata' option of HTMLParser")
async def test_html_drops_script_hidden_and_comments_keeps_title():
    html = (
        b"<!doctype html><html><head><title> My Page </title>"
        b"<style>.a{color:red}</style></head><body>"
        b"<p>Visible paragraph</p>"
        b"<script>stealCookies()</script>"
        b"<div hidden>hidden injection text</div>"
        b'<span aria-hidden="true">aria hidden text</span>'
        b"<!-- comment injection payload --></body></html>"
    )
    doc = await extract_document(html)
    assert doc.title == "My Page"
    assert "Visible paragraph" in doc.text
    assert "stealCookies" not in doc.text
    assert "hidden injection text" not in doc.text
    assert "aria hidden text" not in doc.text
    assert "comment injection payload" not in doc.text


@pytest.mark.unit
async def test_text_char_limit_is_terminal(monkeypatch):
    monkeypatch.setattr(extract, "MAX_TEXT_CHARS", 10)
    with pytest.raises(TerminalIngestionError):
        await extract_document(b"a" * 20)


# --- normalisation ------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.security
def test_zero_width_and_bom_are_stripped():
    assert normalise_text("he​ll﻿o­world‏") == "helloworld"


@pytest.mark.unit
@pytest.mark.security
def test_control_characters_are_stripped_but_newline_kept():
    assert normalise_text("alpha\x00\x07beta\ngamma") == "alphabeta\ngamma"


@pytest.mark.unit
def test_whitespace_runs_collapse_and_blank_lines_capped():
    assert normalise_text("a  \t b\n\n\n\nc") == "a b\n\nc"


@pytest.mark.unit
def test_empty_text_normalises_to_empty():
    assert normalise_text("") == ""


# --- chunking -----------------------------------------------------------------


def _citation() -> dict:
    return {"location": "doc.txt", "title": "Doc"}


@pytest.mark.unit
def test_empty_document_yields_no_chunks():
    assert chunk_document(ExtractedDocument(text=""), citation_base=_citation()) == []


@pytest.mark.unit
def test_invalid_parameters_are_rejected():
    doc = ExtractedDocument(text="hello")
    with pytest.raises(ValueError):
        chunk_document(doc, citation_base=_citation(), target_tokens=0)
    with pytest.raises(ValueError):
        chunk_document(doc, citation_base=_citation(), overlap_ratio=1.0)


@pytest.mark.unit
def test_citation_base_is_carried_with_index_and_heading_path():
    doc = ExtractedDocument(text="# Title\n\nA short paragraph of body text.")
    chunks = chunk_document(doc, citation_base=_citation(), target_tokens=600)
    assert len(chunks) == 1
    citation = chunks[0].citation
    assert citation["location"] == "doc.txt"  # base preserved
    assert citation["chunk_index"] == 0
    assert citation["heading_path"] == ["Title"]


@pytest.mark.unit
def test_heading_path_tracks_hierarchy():
    text = (
        "# Top\n\nIntro under top.\n\n"
        "## Section A\n\nBody of section A.\n\n"
        "## Section B\n\nBody of section B."
    )
    chunks = chunk_document(
        ExtractedDocument(text=text), citation_base=_citation(), target_tokens=600
    )
    paths = [c.citation["heading_path"] for c in chunks]
    assert ["Top"] in paths
    assert ["Top", "Section A"] in paths
    assert ["Top", "Section B"] in paths


@pytest.mark.unit
def test_overlap_shares_content_between_consecutive_chunks():
    sentences = " ".join(f"sentence{i} here." for i in range(40))
    chunks = chunk_document(
        ExtractedDocument(text=sentences),
        citation_base=_citation(),
        target_tokens=5,
        overlap_ratio=0.4,
    )
    assert len(chunks) >= 2
    first_words = set(chunks[0].content.split())
    second_words = set(chunks[1].content.split())
    assert first_words & second_words  # overlap carried forward


@pytest.mark.unit
def test_large_unit_becomes_one_chunk_below_the_titan_ceiling():
    """A single unit larger than the target but below the per-chunk ceiling
    becomes one chunk that still stays under Titan's 8,192-token limit."""
    text = "word " * 5_600  # one unit (~7,000 tokens), no sentence boundaries
    chunks = chunk_document(ExtractedDocument(text=text), citation_base=_citation())
    assert len(chunks) == 1
    assert chunks[0].token_count < 8192
    assert chunks[0].token_count <= MAX_CHUNK_TOKENS


@pytest.mark.unit
def test_normal_chunks_stay_below_the_titan_ceiling():
    text = "\n\n".join(
        f"Paragraph {i} with a little body text here." for i in range(50)
    )
    chunks = chunk_document(ExtractedDocument(text=text), citation_base=_citation())
    assert chunks
    assert all(c.token_count < 8192 for c in chunks)
    assert all(c.token_count <= MAX_CHUNK_TOKENS for c in chunks)


@pytest.mark.unit
def test_no_trailing_overlap_only_chunk():
    """G.4: the final flush must not emit a chunk made only of carried overlap.

    Every chunk must contribute at least one word the previous chunk did not,
    which a bare overlap tail (a strict subset of its predecessor) never does.
    """
    sentences = " ".join(f"token{i} alpha{i} bravo{i}." for i in range(30))
    chunks = chunk_document(
        ExtractedDocument(text=sentences),
        citation_base=_citation(),
        target_tokens=6,
        overlap_ratio=0.5,
    )
    assert len(chunks) >= 2
    for earlier, later in zip(chunks, chunks[1:], strict=False):
        assert set(later.content.split()) - set(earlier.content.split())
