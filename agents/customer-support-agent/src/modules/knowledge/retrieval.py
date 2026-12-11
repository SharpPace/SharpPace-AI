"""Tenant-scoped retrieval and evidence shaping (Tasks 7.06, 7.07, 7.08).

The Retriever embeds the query, runs the tenant-scoped ANN search through the
repository (which sets app.org_id and filters by organisation), and returns
labelled Evidence. organisation_id and knowledge_base_ids come only from the
Django-signed execution context — never from the customer message (CLAUDE.md §6).

Each embedding model has a calibrated minimum similarity (P7-OD8). A model with
no calibrated threshold is refused before any embedding or database work, so a
mis-configured model fails closed rather than serving evidence filtered by a
wrong or default threshold.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from uuid import UUID

from src.infrastructure.untrusted import neutralise_delimiters
from src.modules.knowledge.embeddings.provider import EmbeddingProvider
from src.modules.knowledge.store.repository import ChunkRepository
from src.modules.knowledge.store.session import _sessionmaker


class RetrievalNotCalibratedError(Exception):
    """The active embedding model has no calibrated minimum similarity."""


@dataclass(frozen=True, slots=True)
class Evidence:
    label: str  # S1, S2, ... assigned after filtering
    chunk_id: int
    source_id: str
    content: str
    distance: float
    location: str
    title: str
    fetched_at: str | None = None  # absent for uploaded documents


class Retriever:
    def __init__(
        self,
        *,
        embedding_provider: EmbeddingProvider,
        top_k: int,
        overfetch: int,
        min_score_by_model: Mapping[str, float],
    ) -> None:
        self._embedder = embedding_provider
        self._top_k = top_k
        self._overfetch = overfetch
        self._min_scores: dict[str, float] = dict(min_score_by_model)

    async def retrieve(
        self,
        *,
        organisation_id: UUID,
        knowledge_base_ids: list[UUID],
        model_key: str,
        query: str,
    ) -> list[Evidence]:
        if not query.strip() or not knowledge_base_ids:
            return []
        min_score = self._min_scores.get(model_key)
        if min_score is None:
            raise RetrievalNotCalibratedError(
                f"no calibrated threshold for embedding model {model_key}"
            )
        embedded = await self._embedder.embed_text(query)
        async with _sessionmaker()() as session, session.begin():
            hits = await ChunkRepository(session).search(
                organisation_id=organisation_id,
                query_vector=embedded.vector,
                model_key=model_key,
                knowledge_base_ids=knowledge_base_ids,
                top_k=self._top_k,
                overfetch=self._overfetch,
            )
        evidence: list[Evidence] = []
        label_n = 1
        for hit in hits:
            # cosine distance in [0, 2]; similarity = 1 - distance.
            if (1.0 - hit.distance) < min_score:
                continue
            evidence.append(
                Evidence(
                    label=f"S{label_n}",
                    chunk_id=hit.chunk_id,
                    source_id=hit.source_id,
                    content=hit.content,
                    distance=hit.distance,
                    location=str(hit.citation.get("location", "")),
                    title=str(hit.citation.get("title", "")),
                    fetched_at=hit.citation.get("fetched_at") or None,
                )
            )
            label_n += 1
        return evidence


def format_sources_block(evidence: list[Evidence]) -> str:
    """Render evidence as delimited, labelled source blocks for the prompt.

    Each chunk is wrapped and its own `<` / `>` neutralised so content can never
    forge a closing tag or inject a new source (guide-11, CLAUDE.md §6).
    """
    blocks = []
    for item in evidence:
        safe = neutralise_delimiters(item.content)
        blocks.append(f'<source id="{item.label}">\n{safe}\n</source>')
    return "\n".join(blocks)
