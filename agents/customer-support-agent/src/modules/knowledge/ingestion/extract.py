"""Content-typed extraction for documents (Task 7.03).

Type is detected from the bytes, never from a client-supplied MIME (guide-06).
Every failure is terminal: a corrupt, encrypted, or oversized file is never
retried. Blocking parsers run in a worker thread so the event loop is free.
"""

from __future__ import annotations

import asyncio
import io
import zipfile

from src.modules.knowledge.ingestion.errors import TerminalIngestionError
from src.modules.knowledge.ingestion.schemas import ExtractedDocument

MAX_PDF_PAGES = 500
MAX_TEXT_CHARS = 2_000_000
MAX_DOCX_UNCOMPRESSED_BYTES = 50 * 1024 * 1024  # ZIP-bomb guard


class UnsupportedContentError(TerminalIngestionError):
    error_code = "unsupported_content"


class CorruptDocumentError(TerminalIngestionError):
    error_code = "corrupt_document"


class EncryptedDocumentError(TerminalIngestionError):
    error_code = "encrypted_document"


def _sniff(data: bytes) -> str:
    if data[:5] == b"%PDF-":
        return "pdf"
    if data[:2] == b"PK":  # ZIP container; DOCX if it holds word/
        return "zip"
    head = data[:2048].lstrip().lower()
    if head.startswith(b"<!doctype html") or b"<html" in head:
        return "html"
    return "text"


def _extract_pdf(data: bytes) -> ExtractedDocument:
    from pypdf import PdfReader  # noqa: PLC0415
    from pypdf.errors import PdfReadError  # noqa: PLC0415

    try:
        reader = PdfReader(io.BytesIO(data))
    except PdfReadError as exc:
        raise CorruptDocumentError("PDF could not be parsed") from exc
    if reader.is_encrypted:
        raise EncryptedDocumentError("encrypted PDFs are not supported")
    pages = reader.pages
    if len(pages) > MAX_PDF_PAGES:
        raise TerminalIngestionError("PDF exceeds the page limit")
    parts: list[str] = []
    for page in pages:
        try:
            parts.append(page.extract_text() or "")
        except Exception as exc:  # pypdf raises assorted errors on bad pages
            raise CorruptDocumentError("PDF page could not be read") from exc
    return ExtractedDocument(text="\n\n".join(parts), page_count=len(pages))


def _extract_docx(data: bytes) -> ExtractedDocument:
    from docx import Document  # noqa: PLC0415
    from docx.opc.exceptions import PackageNotFoundError  # noqa: PLC0415

    buffer = io.BytesIO(data)
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            if "word/document.xml" not in archive.namelist():
                raise UnsupportedContentError("ZIP is not a Word document")
            if (
                sum(i.file_size for i in archive.infolist())
                > MAX_DOCX_UNCOMPRESSED_BYTES
            ):
                raise TerminalIngestionError("DOCX uncompressed size exceeds the limit")
    except zipfile.BadZipFile as exc:
        raise CorruptDocumentError("DOCX is not a valid archive") from exc
    try:
        document = Document(buffer)
    except PackageNotFoundError as exc:
        raise CorruptDocumentError("DOCX could not be opened") from exc
    parts = [p.text for p in document.paragraphs if p.text]
    for table in document.tables:
        for row in table.rows:
            cells = [cell.text for cell in row.cells]
            if any(cells):
                parts.append("\t".join(cells))
    return ExtractedDocument(text="\n".join(parts))


def _extract_html(data: bytes) -> ExtractedDocument:
    from bs4 import BeautifulSoup  # noqa: PLC0415

    soup = BeautifulSoup(data, "lxml")
    for tag in soup(["script", "style", "nav", "footer", "noscript", "template"]):
        tag.decompose()
    for hidden in soup.select("[hidden], [aria-hidden=true]"):
        hidden.decompose()
    title = soup.title.string.strip() if soup.title and soup.title.string else ""
    return ExtractedDocument(text=soup.get_text(separator="\n"), title=title)


def _extract_text(data: bytes) -> ExtractedDocument:
    text = data.decode("utf-8", errors="replace")
    if len(text) > MAX_TEXT_CHARS:
        raise TerminalIngestionError("text document exceeds the character limit")
    return ExtractedDocument(text=text)


def _extract_sync(data: bytes) -> ExtractedDocument:
    kind = _sniff(data)
    if kind == "pdf":
        return _extract_pdf(data)
    if kind == "zip":
        return _extract_docx(data)
    if kind == "html":
        return _extract_html(data)
    return _extract_text(data)


async def extract_document(data: bytes, declared_mime: str = "") -> ExtractedDocument:
    """Extract text from document bytes. declared_mime is advisory only.

    Raises TerminalIngestionError (or a subclass) for anything unusable.
    """
    del declared_mime  # detection is by content; the declared type is not trusted
    if not data:
        raise TerminalIngestionError("document is empty")
    return await asyncio.to_thread(_extract_sync, data)
