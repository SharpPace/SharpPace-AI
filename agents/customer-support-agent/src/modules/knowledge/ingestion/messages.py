"""Queue message contract for the knowledge ingestion tasks.

The message carries identifiers and version keys only: no content, no file
names, no secrets (reviewed §5.3). Every job-scoped database read re-checks the
tenant, so an organisation id forged into a message cannot widen access
(CLAUDE.md §6).
"""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from src.modules.knowledge.ingestion.errors import TerminalIngestionError


class IngestionJobMessage(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[1]
    job_id: UUID
    organisation_id: UUID
    knowledge_base_id: UUID
    source_id: UUID
    document_id: UUID | None = None
    source_type: Literal["website", "document", "manual"]
    processing_version: int = Field(ge=1)
    embedding_model_key: str = Field(min_length=1, max_length=100)
    correlation_id: UUID

    @model_validator(mode="after")
    def _document_rule(self) -> IngestionJobMessage:
        # Documents and manual content are stored as KnowledgeDocument rows
        # (P7-OD5). Website sources crawl pages and have no document row.
        if self.source_type in ("document", "manual") and self.document_id is None:
            raise ValueError("document_id is required for document and manual sources")
        if self.source_type == "website" and self.document_id is not None:
            raise ValueError("website sources have no document_id")
        return self


def parse_message(payload: object) -> IngestionJobMessage:
    """Validate a queue payload. Raises TerminalIngestionError: a malformed message is
    never retried."""
    if not isinstance(payload, dict):
        raise TerminalIngestionError("message is not a JSON object")
    try:
        return IngestionJobMessage.model_validate(payload)
    except ValidationError as exc:
        raise TerminalIngestionError("message failed validation") from exc
