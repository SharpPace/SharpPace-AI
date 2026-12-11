"""Task 7.06 — tenant-scoped vector store repository (Appendix F.2 / F.5).

Exercised against a real Postgres + pgvector (see conftest). Covers version
replacement and idempotency, old-version cleanup, input validation before any
write, transaction enforcement, similarity ordering, per-document cap and
content-hash dedup, the HNSW index, and scoped digest lookup.
"""

from __future__ import annotations

import hashlib
import uuid

import pytest
from sqlalchemy import text

from src.modules.knowledge.store.models import EMBED_DIM
from src.modules.knowledge.store.repository import ChunkRepository, StoredChunk

pytestmark = pytest.mark.integration

MK = "fake-embed@1024"


def _sha(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _uid() -> str:
    return str(uuid.uuid4())


def _vec(*nonzero: tuple[int, float]) -> list[float]:
    vector = [0.0] * EMBED_DIM
    for index, value in nonzero:
        vector[index] = value
    return vector


def _chunk(
    index: int, content: str, *, vector: list[float], sha: str | None = None
) -> StoredChunk:
    return StoredChunk(
        index=index,
        content=content,
        token_count=3,
        citation={"title": "t", "location": content},
        content_sha256=sha or _sha(content),
        vector=vector,
    )


async def _write(session, *, org, kb, source, document, version, chunks) -> int:
    async with session.begin():
        return await ChunkRepository(session).replace_source_chunks(
            organisation_id=org,
            knowledge_base_id=kb,
            source_id=source,
            document_id=document,
            processing_version=version,
            model_key=MK,
            chunks=chunks,
        )


async def _count(session, table: str, org: str) -> int:
    async with session.begin():
        await session.execute(
            text("SELECT set_config('app.org_id', :o, true)"), {"o": org}
        )
        return (
            await session.execute(
                text(f"SELECT count(*) FROM {table} WHERE organisation_id = :o"),  # noqa: S608
                {"o": org},
            )
        ).scalar_one()


async def _search(session, *, org, kb, query, top_k=5, overfetch=4):
    async with session.begin():
        return await ChunkRepository(session).search(
            organisation_id=org,
            query_vector=query,
            model_key=MK,
            knowledge_base_ids=[kb],
            top_k=top_k,
            overfetch=overfetch,
        )


async def test_replace_writes_version_and_embeddings(db_session):
    org, kb, src, doc = _uid(), _uid(), _uid(), _uid()
    written = await _write(
        db_session,
        org=org,
        kb=kb,
        source=src,
        document=doc,
        version=1,
        chunks=[
            _chunk(0, "hello", vector=_vec((0, 1.0))),
            _chunk(1, "world", vector=_vec((1, 1.0))),
        ],
    )
    assert written == 2
    assert await _count(db_session, "knowledge_chunk", org) == 2
    assert await _count(db_session, "chunk_embedding", org) == 2


async def test_replace_is_idempotent_on_redelivery(db_session):
    org, kb, src, doc = _uid(), _uid(), _uid(), _uid()
    chunks = [
        _chunk(0, "hello", vector=_vec((0, 1.0))),
        _chunk(1, "world", vector=_vec((1, 1.0))),
    ]
    await _write(
        db_session, org=org, kb=kb, source=src, document=doc, version=1, chunks=chunks
    )
    await _write(
        db_session, org=org, kb=kb, source=src, document=doc, version=1, chunks=chunks
    )
    assert await _count(db_session, "knowledge_chunk", org) == 2
    assert await _count(db_session, "chunk_embedding", org) == 2


async def test_older_versions_removed(db_session):
    org, kb, src, doc = _uid(), _uid(), _uid(), _uid()
    await _write(
        db_session,
        org=org,
        kb=kb,
        source=src,
        document=doc,
        version=1,
        chunks=[
            _chunk(0, "v1a", vector=_vec((0, 1.0))),
            _chunk(1, "v1b", vector=_vec((1, 1.0))),
        ],
    )
    await _write(
        db_session,
        org=org,
        kb=kb,
        source=src,
        document=doc,
        version=2,
        chunks=[
            _chunk(0, "v2a", vector=_vec((0, 1.0))),
            _chunk(1, "v2b", vector=_vec((1, 1.0))),
            _chunk(2, "v2c", vector=_vec((2, 1.0))),
        ],
    )
    assert await _count(db_session, "knowledge_chunk", org) == 3
    async with db_session.begin():
        await db_session.execute(
            text("SELECT set_config('app.org_id', :o, true)"), {"o": org}
        )
        versions = (
            (
                await db_session.execute(
                    text(
                        "SELECT DISTINCT processing_version FROM knowledge_chunk "
                        "WHERE organisation_id = :o"
                    ),
                    {"o": org},
                )
            )
            .scalars()
            .all()
        )
    assert versions == [2]


async def test_invalid_chunks_refused_before_write(db_session):
    org, kb, src, doc = _uid(), _uid(), _uid(), _uid()
    repo = ChunkRepository(db_session)

    duplicate_index = [
        _chunk(0, "a", vector=_vec((0, 1.0))),
        _chunk(0, "b", vector=_vec((1, 1.0))),
    ]
    with pytest.raises(ValueError):
        async with db_session.begin():
            await repo.replace_source_chunks(
                organisation_id=org,
                knowledge_base_id=kb,
                source_id=src,
                document_id=doc,
                processing_version=1,
                model_key=MK,
                chunks=duplicate_index,
            )
    assert await _count(db_session, "knowledge_chunk", org) == 0

    wrong_dimension = [
        StoredChunk(
            index=0,
            content="a",
            token_count=1,
            citation={},
            content_sha256=_sha("a"),
            vector=[0.0] * 10,
        )
    ]
    with pytest.raises(ValueError):
        async with db_session.begin():
            await repo.replace_source_chunks(
                organisation_id=org,
                knowledge_base_id=kb,
                source_id=src,
                document_id=doc,
                processing_version=1,
                model_key=MK,
                chunks=wrong_dimension,
            )
    assert await _count(db_session, "knowledge_chunk", org) == 0


async def test_requires_transaction(db_session):
    repo = ChunkRepository(db_session)
    with pytest.raises(RuntimeError):
        await repo.replace_source_chunks(
            organisation_id=_uid(),
            knowledge_base_id=_uid(),
            source_id=_uid(),
            document_id=_uid(),
            processing_version=1,
            model_key=MK,
            chunks=[_chunk(0, "x", vector=_vec((0, 1.0)))],
        )


async def test_non_uuid_refused(db_session):
    repo = ChunkRepository(db_session)
    with pytest.raises(ValueError):
        async with db_session.begin():
            await repo.replace_source_chunks(
                organisation_id="not-a-uuid",
                knowledge_base_id=_uid(),
                source_id=_uid(),
                document_id=_uid(),
                processing_version=1,
                model_key=MK,
                chunks=[_chunk(0, "x", vector=_vec((0, 1.0)))],
            )


async def test_search_orders_by_distance(db_session):
    org, kb = _uid(), _uid()
    near, mid, far = _uid(), _uid(), _uid()
    await _write(
        db_session,
        org=org,
        kb=kb,
        source=near,
        document=near,
        version=1,
        chunks=[_chunk(0, "a", vector=_vec((0, 1.0)))],
    )
    await _write(
        db_session,
        org=org,
        kb=kb,
        source=mid,
        document=mid,
        version=1,
        chunks=[_chunk(0, "b", vector=_vec((0, 0.8), (1, 0.6)))],
    )
    await _write(
        db_session,
        org=org,
        kb=kb,
        source=far,
        document=far,
        version=1,
        chunks=[_chunk(0, "c", vector=_vec((1, 1.0)))],
    )

    hits = await _search(db_session, org=org, kb=kb, query=_vec((0, 1.0)), top_k=3)

    assert [h.source_id for h in hits] == [near, mid, far]
    assert hits[0].distance <= hits[1].distance <= hits[2].distance


async def test_search_dedup_and_document_cap(db_session):
    kb = _uid()

    # Per-document cap: one document, three chunks, at most two returned.
    org_cap, doc = _uid(), _uid()
    await _write(
        db_session,
        org=org_cap,
        kb=kb,
        source=doc,
        document=doc,
        version=1,
        chunks=[
            _chunk(0, "d0", vector=_vec((0, 1.0))),
            _chunk(1, "d1", vector=_vec((0, 0.9), (1, 0.1))),
            _chunk(2, "d2", vector=_vec((0, 0.8), (1, 0.2))),
        ],
    )
    cap_hits = await _search(
        db_session, org=org_cap, kb=kb, query=_vec((0, 1.0)), top_k=5
    )
    assert len(cap_hits) == 2
    assert {h.document_id for h in cap_hits} == {doc}

    # Content-hash dedup: identical content across two documents returns once.
    org_dedup, doc_e, doc_f = _uid(), _uid(), _uid()
    sha_dup = _sha("identical content")
    await _write(
        db_session,
        org=org_dedup,
        kb=kb,
        source=doc_e,
        document=doc_e,
        version=1,
        chunks=[_chunk(0, "copy-e", vector=_vec((2, 1.0)), sha=sha_dup)],
    )
    await _write(
        db_session,
        org=org_dedup,
        kb=kb,
        source=doc_f,
        document=doc_f,
        version=1,
        chunks=[_chunk(0, "copy-f", vector=_vec((2, 0.99), (3, 0.01)), sha=sha_dup)],
    )
    dedup_hits = await _search(
        db_session, org=org_dedup, kb=kb, query=_vec((2, 1.0)), top_k=5
    )
    assert len(dedup_hits) == 1


async def test_digest_lookup_scoped(db_session):
    org_a, org_b, kb = _uid(), _uid(), _uid()
    shared = _sha("shared text")
    vec_a, vec_b = _vec((5, 1.0)), _vec((6, 1.0))
    await _write(
        db_session,
        org=org_a,
        kb=kb,
        source=_uid(),
        document=_uid(),
        version=1,
        chunks=[_chunk(0, "a", vector=vec_a, sha=shared)],
    )
    await _write(
        db_session,
        org=org_b,
        kb=kb,
        source=_uid(),
        document=_uid(),
        version=1,
        chunks=[_chunk(0, "b", vector=vec_b, sha=shared)],
    )

    async with db_session.begin():
        found = await ChunkRepository(db_session).find_embeddings_by_digest(
            organisation_id=org_a, model_key=MK, digests={shared}
        )
    assert set(found) == {shared}
    assert found[shared] == vec_a  # org B's identical hash never leaks

    async with db_session.begin():
        other_model = await ChunkRepository(db_session).find_embeddings_by_digest(
            organisation_id=org_a, model_key="other@1024", digests={shared}
        )
    assert other_model == {}


async def test_hnsw_index_present(db_engine):
    async with db_engine.begin() as conn:
        row = (
            await conn.execute(
                text(
                    "SELECT indexdef FROM pg_indexes "
                    "WHERE indexname = 'ix_chunk_embedding_hnsw'"
                )
            )
        ).first()
    assert row is not None
    assert "hnsw" in row[0].lower()
    assert "vector_cosine_ops" in row[0].lower()
