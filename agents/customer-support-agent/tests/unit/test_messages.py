"""Task 7.01 — ingestion queue message contract (Appendix D.2 / D.7).

The queue message carries identifiers and version keys only (no content, no
file names, no secrets). A malformed message is terminal: it is never retried,
because a retry would repeat the same validation failure. The document rule ties
`document_id` to `source_type` so a website job cannot smuggle a document id and
a document job cannot omit one.
"""

from __future__ import annotations

from uuid import uuid4

import pytest
from pydantic import ValidationError

from src.modules.knowledge.ingestion.errors import TerminalIngestionError
from src.modules.knowledge.ingestion.messages import IngestionJobMessage, parse_message


def _fields(source_type: str = "document", **over: object) -> dict:
    data: dict = {
        "schema_version": 1,
        "job_id": str(uuid4()),
        "organisation_id": str(uuid4()),
        "knowledge_base_id": str(uuid4()),
        "source_id": str(uuid4()),
        "source_type": source_type,
        "processing_version": 2,
        "embedding_model_key": "amazon.titan-embed-text-v2:0@1024",
        "correlation_id": str(uuid4()),
    }
    if source_type in ("document", "manual"):
        data["document_id"] = str(uuid4())
    data.update(over)
    return data


@pytest.mark.unit
def test_valid_document_message_parses():
    message = parse_message(_fields("document"))
    assert message.source_type == "document"
    assert message.document_id is not None
    assert message.processing_version == 2


@pytest.mark.unit
def test_message_is_frozen():
    """The message is an immutable contract: it cannot be mutated after parsing."""
    message = parse_message(_fields("document"))
    with pytest.raises(ValidationError):
        message.processing_version = 5  # type: ignore[misc]


@pytest.mark.unit
def test_unknown_field_is_rejected():
    """extra='forbid': an unexpected key is a malformed message, hence terminal."""
    with pytest.raises(TerminalIngestionError):
        parse_message(_fields("document", surprise="x"))


@pytest.mark.unit
def test_document_without_document_id_is_terminal():
    payload = _fields("document")
    del payload["document_id"]
    with pytest.raises(TerminalIngestionError):
        parse_message(payload)


@pytest.mark.unit
def test_manual_without_document_id_is_terminal():
    payload = _fields("manual")
    del payload["document_id"]
    with pytest.raises(TerminalIngestionError):
        parse_message(payload)


@pytest.mark.unit
def test_website_with_document_id_is_terminal():
    """A website source crawls pages and has no document row (P7-OD5)."""
    payload = _fields("website", document_id=str(uuid4()))
    with pytest.raises(TerminalIngestionError):
        parse_message(payload)


@pytest.mark.unit
def test_website_without_document_id_parses():
    message = parse_message(_fields("website"))
    assert message.source_type == "website"
    assert message.document_id is None


@pytest.mark.unit
def test_non_dict_payload_is_terminal():
    with pytest.raises(TerminalIngestionError):
        parse_message(["not", "an", "object"])


@pytest.mark.unit
def test_wrong_schema_version_is_terminal():
    with pytest.raises(TerminalIngestionError):
        parse_message(_fields("document", schema_version=2))


@pytest.mark.unit
def test_zero_processing_version_is_terminal():
    with pytest.raises(TerminalIngestionError):
        parse_message(_fields("document", processing_version=0))


@pytest.mark.unit
def test_unknown_source_type_is_terminal():
    payload = _fields("document")
    payload["source_type"] = "ftp"
    with pytest.raises(TerminalIngestionError):
        parse_message(payload)


@pytest.mark.unit
def test_non_uuid_identifier_is_terminal():
    with pytest.raises(TerminalIngestionError):
        parse_message(_fields("document", organisation_id="not-a-uuid"))


@pytest.mark.unit
def test_direct_construction_enforces_document_rule():
    """The validator runs on normal construction too, not only via parse_message."""
    with pytest.raises(ValidationError):
        IngestionJobMessage(**_fields("website", document_id=str(uuid4())))
