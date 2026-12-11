"""Tasks 7.06/7.07 — cross-tenant isolation release gate (RR-A, Appendix F.5).

Two layers are proven independently:
1. Application filters: org A never retrieves org B's rows, even when both hold
   identical content and identical vectors (`test_cross_tenant_search_empty`).
2. PostgreSQL row-level security alone: connected as a non-superuser role, a
   raw query with the application `WHERE` omitted still returns only the rows of
   the organisation set in `app.org_id`, and none when it is unset
   (`test_rls_alone_blocks_cross_tenant`).

A superuser bypasses RLS, so layer 2 must use the dedicated `rls_probe` role.
"""

from __future__ import annotations

import hashlib
import uuid

import pytest
from sqlalchemy import text

from src.modules.knowledge.store.models import EMBED_DIM
from src.modules.knowledge.store.repository import ChunkRepository, StoredChunk

pytestmark = [pytest.mark.integration, pytest.mark.security]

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


def _chunk(content: str, *, vector: list[float], sha: str | None = None) -> StoredChunk:
    return StoredChunk(
        index=0,
        content=content,
        token_count=1,
        citation={},
        content_sha256=sha or _sha(content),
        vector=vector,
    )


async def _write(session, *, org, kb, source, chunk) -> None:
    async with session.begin():
        await ChunkRepository(session).replace_source_chunks(
            organisation_id=org,
            knowledge_base_id=kb,
            source_id=source,
            document_id=source,
            processing_version=1,
            model_key=MK,
            chunks=[chunk],
        )


async def test_cross_tenant_search_empty(db_session):
    """Identical content and vectors in two orgs: org A sees only its own."""
    org_a, org_b, kb_a, kb_b = _uid(), _uid(), _uid(), _uid()
    src_a, src_b = _uid(), _uid()
    shared, vector = _sha("identical"), _vec((0, 1.0))
    await _write(
        db_session,
        org=org_a,
        kb=kb_a,
        source=src_a,
        chunk=_chunk("x", vector=vector, sha=shared),
    )
    await _write(
        db_session,
        org=org_b,
        kb=kb_b,
        source=src_b,
        chunk=_chunk("x", vector=vector, sha=shared),
    )

    async with db_session.begin():
        own = await ChunkRepository(db_session).search(
            organisation_id=org_a,
            query_vector=vector,
            model_key=MK,
            knowledge_base_ids=[kb_a],
            top_k=10,
            overfetch=4,
        )
    assert [h.source_id for h in own] == [src_a]

    # Even requesting org B's knowledge base as org A returns nothing.
    async with db_session.begin():
        cross = await ChunkRepository(db_session).search(
            organisation_id=org_a,
            query_vector=vector,
            model_key=MK,
            knowledge_base_ids=[kb_b],
            top_k=10,
            overfetch=4,
        )
    assert cross == []


async def test_rls_alone_blocks_cross_tenant(db_session, rls_engine):
    """With the application filter removed, RLS alone enforces the boundary."""
    org_a, org_b, kb = _uid(), _uid(), _uid()
    await _write(
        db_session,
        org=org_a,
        kb=kb,
        source=_uid(),
        chunk=_chunk("a", vector=_vec((0, 1.0))),
    )
    await _write(
        db_session,
        org=org_b,
        kb=kb,
        source=_uid(),
        chunk=_chunk("b", vector=_vec((1, 1.0))),
    )

    async with rls_engine.connect() as conn:
        # Fail closed: on a fresh connection app.org_id is unset, so the policy
        # (current_setting('app.org_id', true) is NULL) makes no row visible.
        async with conn.begin():
            rows_none = (
                (
                    await conn.execute(
                        text("SELECT organisation_id FROM knowledge_chunk")
                    )
                )
                .scalars()
                .all()
            )
        assert rows_none == []

        async with conn.begin():
            await conn.execute(
                text("SELECT set_config('app.org_id', :o, true)"), {"o": org_a}
            )
            rows_a = (
                (
                    await conn.execute(
                        text("SELECT DISTINCT organisation_id FROM knowledge_chunk")
                    )
                )
                .scalars()
                .all()
            )
        assert [str(x) for x in rows_a] == [org_a]

        async with conn.begin():
            await conn.execute(
                text("SELECT set_config('app.org_id', :o, true)"), {"o": org_b}
            )
            rows_b = (
                (
                    await conn.execute(
                        text("SELECT DISTINCT organisation_id FROM knowledge_chunk")
                    )
                )
                .scalars()
                .all()
            )
        assert [str(x) for x in rows_b] == [org_b]
