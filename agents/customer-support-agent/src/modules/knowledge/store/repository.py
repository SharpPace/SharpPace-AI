"""Tenant-scoped repository for the AI-service vector store (reviewed §6.2, RR-A).

The only query surface for knowledge_chunk and chunk_embedding. Every method:
- takes organisation_id as a required keyword argument, validated as a UUID;
- sets app.org_id for the current transaction, so PostgreSQL row-level security
  applies (set_config with is_local = true);
- filters on organisation_id explicitly, as defence in depth.

The caller owns the transaction: open it with session.begin(). Methods flush
but never commit. Methods refuse to run outside a transaction, because
set_config(..., true) would otherwise be lost at autocommit.

A chunk carries its own document_id (Option A, 7.02): a website job writes the
chunks of many pages in one call. A chunk without one takes the call's default.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy import and_, delete, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.modules.knowledge.store.models import EMBED_DIM, ChunkEmbedding, KnowledgeChunk


@dataclass(frozen=True, slots=True)
class StoredChunk:
    index: int
    content: str
    token_count: int
    citation: dict[str, Any]
    content_sha256: str
    vector: Sequence[float]
    document_id: str | None = None


@dataclass(frozen=True, slots=True)
class SearchHit:
    chunk_id: int
    source_id: str
    document_id: str | None
    content: str
    citation: dict[str, Any]
    content_sha256: str
    distance: float


def _uuid_text(value: object, field: str) -> str:
    try:
        return str(uuid.UUID(str(value)))
    except ValueError as exc:
        raise ValueError(f"{field} must be a UUID") from exc


def _validate_chunks(chunks: Sequence[StoredChunk]) -> None:
    indexes = [c.index for c in chunks]
    if len(set(indexes)) != len(indexes):
        raise ValueError("chunk indexes must be unique within one processing version")
    for c in chunks:
        if c.index < 0 or c.token_count < 0:
            raise ValueError("chunk index and token_count must be non-negative")
        if len(c.content_sha256) != 64:
            raise ValueError("content_sha256 must be a 64-character hex digest")
        if len(c.vector) != EMBED_DIM:
            raise ValueError(f"vector must have {EMBED_DIM} dimensions")


def _chunk_document_ids(
    chunks: Sequence[StoredChunk], default: str | None
) -> list[str]:
    """One document id per chunk: the chunk's own, else the call's default."""
    ids: list[str] = []
    for c in chunks:
        raw = c.document_id if c.document_id is not None else default
        if raw is None:
            raise ValueError("every chunk needs a document_id")
        ids.append(_uuid_text(raw, "document_id"))
    return ids


class ChunkRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    def _require_transaction(self) -> None:
        if not self._session.in_transaction():
            raise RuntimeError(
                "ChunkRepository methods must run inside session.begin()"
            )

    async def _scope(self, organisation_id: str) -> None:
        # is_local = true: the setting lasts only for the current transaction.
        await self._session.execute(
            text("SELECT set_config('app.org_id', :org, true)"),
            {"org": organisation_id},
        )

    async def _delete_chunks(self, organisation_id: str, *conditions: Any) -> int:
        result = await self._session.execute(
            delete(KnowledgeChunk).where(
                KnowledgeChunk.organisation_id == organisation_id, *conditions
            )
        )
        return result.rowcount

    async def replace_source_chunks(
        self,
        *,
        organisation_id: object,
        knowledge_base_id: object,
        source_id: object,
        document_id: object | None = None,
        processing_version: int,
        model_key: str,
        chunks: Sequence[StoredChunk],
    ) -> int:
        """Write one processing version, then remove older versions of the source.

        Idempotent on redelivery: the same version is cleared first (embeddings
        cascade), so a repeated write replaces rather than duplicates. Returns the
        number of chunks written.
        """
        org = _uuid_text(organisation_id, "organisation_id")
        kb = _uuid_text(knowledge_base_id, "knowledge_base_id")
        src = _uuid_text(source_id, "source_id")
        default_doc = (
            None if document_id is None else _uuid_text(document_id, "document_id")
        )
        if processing_version < 1:
            raise ValueError("processing_version must be at least 1")
        if not model_key:
            raise ValueError("model_key is required")
        _validate_chunks(chunks)
        chunk_doc_ids = _chunk_document_ids(chunks, default_doc)
        self._require_transaction()
        await self._scope(org)

        await self._delete_chunks(
            org,
            KnowledgeChunk.source_id == src,
            KnowledgeChunk.processing_version == processing_version,
        )
        if not chunks:
            await self._session.flush()
            return 0

        await self._session.execute(
            insert(KnowledgeChunk),
            [
                {
                    "organisation_id": org,
                    "knowledge_base_id": kb,
                    "source_id": src,
                    "document_id": doc,
                    "processing_version": processing_version,
                    "chunk_index": c.index,
                    "chunker_version": "v1",
                    "content": c.content,
                    "content_sha256": c.content_sha256,
                    "token_count": c.token_count,
                    "citation": c.citation,
                }
                for c, doc in zip(chunks, chunk_doc_ids, strict=True)
            ],
        )

        # RETURNING order is not guaranteed by SQL, so map ids by chunk_index.
        rows = (
            await self._session.execute(
                select(KnowledgeChunk.id, KnowledgeChunk.chunk_index).where(
                    KnowledgeChunk.organisation_id == org,
                    KnowledgeChunk.source_id == src,
                    KnowledgeChunk.processing_version == processing_version,
                )
            )
        ).all()
        id_by_index = {row.chunk_index: row.id for row in rows}

        embedding_rows = [
            {
                "chunk_id": id_by_index[c.index],
                "organisation_id": org,
                "knowledge_base_id": kb,
                "model_key": model_key,
                "embedding": list(c.vector),
            }
            for c in chunks
        ]
        upsert = insert(ChunkEmbedding).values(embedding_rows)
        upsert = upsert.on_conflict_do_update(
            index_elements=["chunk_id", "model_key"],
            set_={
                "embedding": upsert.excluded.embedding,
                "organisation_id": upsert.excluded.organisation_id,
                "knowledge_base_id": upsert.excluded.knowledge_base_id,
            },
        )
        await self._session.execute(upsert)

        # Contract: drop older processing versions of this source only.
        await self._delete_chunks(
            org,
            KnowledgeChunk.source_id == src,
            KnowledgeChunk.processing_version < processing_version,
        )
        await self._session.flush()
        return len(chunks)

    async def find_embeddings_by_digest(
        self,
        *,
        organisation_id: object,
        model_key: str,
        digests: set[str],
    ) -> dict[str, list[float]]:
        """Return stored vectors for content hashes already embedded under model_key."""
        org = _uuid_text(organisation_id, "organisation_id")
        if not digests:
            return {}
        self._require_transaction()
        await self._scope(org)
        result = await self._session.execute(
            select(KnowledgeChunk.content_sha256, ChunkEmbedding.embedding)
            .join(ChunkEmbedding, ChunkEmbedding.chunk_id == KnowledgeChunk.id)
            .where(
                KnowledgeChunk.organisation_id == org,
                ChunkEmbedding.organisation_id == org,
                ChunkEmbedding.model_key == model_key,
                KnowledgeChunk.content_sha256.in_(sorted(digests)),
            )
        )
        return {sha: list(vector) for sha, vector in result.all()}

    async def search(
        self,
        *,
        organisation_id: object,
        query_vector: Sequence[float],
        model_key: str,
        knowledge_base_ids: Sequence[object],
        top_k: int,
        overfetch: int,
        ef_search: int = 80,
        max_scan_tuples: int = 20000,
        max_chunks_per_document: int = 2,
    ) -> list[SearchHit]:
        """Tenant-scoped similarity search (P7-OD7, P7-OD8).

        Over-fetches top_k * overfetch candidates by cosine distance, then
        applies, in order: content-hash dedup, max chunks per document, and the
        top_k cut. Labels ([S1..Sn]) are assigned by the caller after this.
        """
        org = _uuid_text(organisation_id, "organisation_id")
        kb_ids = sorted(
            {_uuid_text(k, "knowledge_base_id") for k in knowledge_base_ids}
        )
        if not kb_ids or top_k < 1 or overfetch < 1:
            return []
        if len(query_vector) != EMBED_DIM:
            raise ValueError(f"query_vector must have {EMBED_DIM} dimensions")
        self._require_transaction()
        await self._scope(org)

        # Session-local HNSW settings. Values are integers, validated by int().
        await self._session.execute(
            text(f"SET LOCAL hnsw.ef_search = {int(ef_search)}")
        )
        await self._session.execute(
            text("SET LOCAL hnsw.iterative_scan = relaxed_order")
        )
        await self._session.execute(
            text(f"SET LOCAL hnsw.max_scan_tuples = {int(max_scan_tuples)}")
        )

        distance = ChunkEmbedding.embedding.cosine_distance(list(query_vector))
        stmt = (
            select(KnowledgeChunk, distance.label("distance"))
            .join(
                ChunkEmbedding,
                and_(
                    ChunkEmbedding.chunk_id == KnowledgeChunk.id,
                    ChunkEmbedding.model_key == model_key,
                ),
            )
            .where(
                KnowledgeChunk.organisation_id == org,
                ChunkEmbedding.organisation_id == org,
                KnowledgeChunk.knowledge_base_id.in_(kb_ids),
                ChunkEmbedding.knowledge_base_id.in_(kb_ids),
            )
            .order_by(distance)
            .limit(top_k * overfetch)
        )
        rows = (await self._session.execute(stmt)).all()

        hits: list[SearchHit] = []
        seen_digests: set[str] = set()
        per_document: dict[str, int] = {}
        for chunk, dist in rows:
            if chunk.content_sha256 in seen_digests:
                continue
            document_key = chunk.document_id or chunk.source_id
            if per_document.get(document_key, 0) >= max_chunks_per_document:
                continue
            seen_digests.add(chunk.content_sha256)
            per_document[document_key] = per_document.get(document_key, 0) + 1
            hits.append(
                SearchHit(
                    chunk_id=chunk.id,
                    source_id=chunk.source_id,
                    document_id=chunk.document_id,
                    content=chunk.content,
                    citation=chunk.citation,
                    content_sha256=chunk.content_sha256,
                    distance=float(dist),
                )
            )
            if len(hits) == top_k:
                break
        return hits

    async def delete_source_chunks(
        self, *, organisation_id: object, source_id: object
    ) -> int:
        org = _uuid_text(organisation_id, "organisation_id")
        src = _uuid_text(source_id, "source_id")
        self._require_transaction()
        await self._scope(org)
        return await self._delete_chunks(org, KnowledgeChunk.source_id == src)

    async def delete_document_chunks(
        self, *, organisation_id: object, document_id: object
    ) -> int:
        org = _uuid_text(organisation_id, "organisation_id")
        doc = _uuid_text(document_id, "document_id")
        self._require_transaction()
        await self._scope(org)
        return await self._delete_chunks(org, KnowledgeChunk.document_id == doc)

    async def delete_org_chunks(self, *, organisation_id: object) -> int:
        org = _uuid_text(organisation_id, "organisation_id")
        self._require_transaction()
        await self._scope(org)
        return await self._delete_chunks(org)

    async def delete_orphaned_chunks(
        self, *, organisation_id: object, active_source_ids: Sequence[object]
    ) -> int:
        """Delete rows whose source is not in the active set (reconciler, §6.5).

        Keyed on source, not (source, version): a version still being ingested is
        not yet current in Django and must survive. Older versions of active
        sources are removed by replace_source_chunks, so they are not handled here.
        An empty active set deletes every row for the organisation.
        """
        org = _uuid_text(organisation_id, "organisation_id")
        active = sorted({_uuid_text(s, "source_id") for s in active_source_ids})
        self._require_transaction()
        await self._scope(org)
        if not active:
            return await self._delete_chunks(org)
        return await self._delete_chunks(org, KnowledgeChunk.source_id.not_in(active))
