"""Shared ingestion value types (Tasks 7.03, 7.04)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ExtractedDocument(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    text: str
    page_count: int = Field(default=0, ge=0)
    title: str = ""


class Chunk(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    index: int = Field(ge=0)
    content: str = Field(min_length=1)
    token_count: int = Field(ge=0)
    citation: dict[str, Any] = Field(default_factory=dict)
