"""Request and response models for the signed domain-check route (Task 7.02b)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Reason = Literal[
    "ok",
    "mismatch",
    "not_found",
    "too_large",
    "unsafe",
    "not_resolvable",
    "unreachable",
]


class DomainCheckRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    domain: str = Field(min_length=1, max_length=253)
    token: str = Field(min_length=32, max_length=64)


class DomainCheckResponse(BaseModel):
    verified: bool
    reason: Reason
