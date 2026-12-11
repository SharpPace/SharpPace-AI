"""Coverage audit, part 2: ChunkRepository validation and scoped deletes.

The repository's SQL is exercised against a real Postgres in the integration
suite. These tests need no database. They use a recording session to check the
two properties that matter for tenant isolation:

- every delete is scoped by `organisation_id` (the value passed in), and by the
  narrower key (source, document) when one applies;
- every write path refuses to run outside a transaction, because the tenant
  setting (`set_config(..., true)`) would otherwise be lost at autocommit.

Input validation (identifiers, versions, vector sizes, digests) is checked before
any statement is sent.
"""

from __future__ import annotations

import types
from uuid import uuid4

import pytest

from src.modules.knowledge.store.models import EMBED_DIM
from src.modules.knowledge.store.repository import (
    ChunkRepository,
    StoredChunk,
    _chunk_document_ids,
    _validate_chunks,
)


class _FakeSession:
    """Records statements; reports a fixed rowcount for every execute."""

    def __init__(self, *, in_transaction: bool = True, rowcount: int = 4) -> None:
        self._in_transaction = in_transaction
        self._rowcount = rowcount
        self.executed: list[tuple] = []
        self.flushed = 0

    def in_transaction(self) -> bool:
        return self._in_transaction

    async def execute(self, statement, params=None):
        self.executed.append((statement, params))
        return types.SimpleNamespace(rowcount=self._rowcount)

    async def flush(self) -> None:
        self.flushed += 1


def _uid() -> str:
    return str(uuid4())


def _chunk(index: int = 0, **over) -> StoredChunk:
    fields = {
        "index": index,
        "content": "text",
        "token_count": 1,
        "citation": {},
        "content_sha256": "a" * 64,
        "vector": [0.0] * EMBED_DIM,
    }
    fields.update(over)
    return StoredChunk(**fields)


def _where_values(statement) -> list:
    return list(statement.compile().params.values())


# --- validation ------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.parametrize("field", ["index", "token_count"])
def test_negative_index_or_token_count_is_refused(field):
    with pytest.raises(ValueError, match="non-negative"):
        _validate_chunks([_chunk(**{field: -1})])


@pytest.mark.unit
def test_a_digest_that_is_not_64_characters_is_refused():
    with pytest.raises(ValueError, match="64-character"):
        _validate_chunks([_chunk(content_sha256="abc")])


@pytest.mark.unit
def test_a_chunk_without_a_document_id_needs_a_default():
    with pytest.raises(ValueError, match="document_id"):
        _chunk_document_ids([_chunk()], None)


@pytest.mark.unit
def test_a_chunk_uses_its_own_document_id_before_the_default():
    own, default = _uid(), _uid()
    ids = _chunk_document_ids([_chunk(0, document_id=own), _chunk(1)], default)
    assert ids == [own, default]


@pytest.mark.unit
async def test_replace_refuses_a_processing_version_below_one():
    repo = ChunkRepository(_FakeSession())
    with pytest.raises(ValueError, match="processing_version"):
        await repo.replace_source_chunks(
            organisation_id=_uid(),
            knowledge_base_id=_uid(),
            source_id=_uid(),
            processing_version=0,
            model_key="m@1024",
            chunks=[],
        )


@pytest.mark.unit
async def test_replace_refuses_an_empty_model_key():
    repo = ChunkRepository(_FakeSession())
    with pytest.raises(ValueError, match="model_key"):
        await repo.replace_source_chunks(
            organisation_id=_uid(),
            knowledge_base_id=_uid(),
            source_id=_uid(),
            processing_version=1,
            model_key="",
            chunks=[],
        )


@pytest.mark.unit
async def test_replacing_with_no_chunks_clears_the_version_and_writes_nothing():
    session = _FakeSession()
    org, source = _uid(), _uid()

    written = await ChunkRepository(session).replace_source_chunks(
        organisation_id=org,
        knowledge_base_id=_uid(),
        source_id=source,
        processing_version=2,
        model_key="m@1024",
        chunks=[],
    )

    assert written == 0
    assert session.flushed == 1
    scope, delete = session.executed  # tenant scope, then the version delete only
    assert scope[1] == {"org": org}
    assert str(delete[0]).startswith("DELETE FROM knowledge_chunk")
    assert {org, source, 2} <= set(_where_values(delete[0]))


@pytest.mark.unit
async def test_finding_embeddings_for_no_digests_never_touches_the_database():
    session = _FakeSession()
    found = await ChunkRepository(session).find_embeddings_by_digest(
        organisation_id=_uid(), model_key="m@1024", digests=set()
    )
    assert found == {}
    assert session.executed == []


@pytest.mark.unit
async def test_search_without_knowledge_bases_or_with_no_room_returns_nothing():
    session = _FakeSession()
    repo = ChunkRepository(session)
    vector = [0.0] * EMBED_DIM
    common = {"organisation_id": _uid(), "query_vector": vector, "model_key": "m@1024"}

    assert (
        await repo.search(**common, knowledge_base_ids=[], top_k=3, overfetch=2) == []
    )
    assert (
        await repo.search(**common, knowledge_base_ids=[_uid()], top_k=0, overfetch=2)
        == []
    )
    assert session.executed == []


@pytest.mark.unit
async def test_search_refuses_a_query_vector_of_the_wrong_size():
    with pytest.raises(ValueError, match="dimensions"):
        await ChunkRepository(_FakeSession()).search(
            organisation_id=_uid(),
            query_vector=[0.0] * (EMBED_DIM - 1),
            model_key="m@1024",
            knowledge_base_ids=[_uid()],
            top_k=3,
            overfetch=2,
        )


# --- scoped deletes --------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.security
async def test_deleting_a_source_is_scoped_to_the_organisation_and_the_source():
    session = _FakeSession(rowcount=7)
    org, source = _uid(), _uid()

    removed = await ChunkRepository(session).delete_source_chunks(
        organisation_id=org, source_id=source
    )

    assert removed == 7
    scope, delete = session.executed
    assert scope[1] == {"org": org}
    sql = str(delete[0])
    assert "organisation_id" in sql and "source_id" in sql
    assert {org, source} <= set(_where_values(delete[0]))


@pytest.mark.unit
@pytest.mark.security
async def test_deleting_a_document_is_scoped_to_the_organisation_and_the_document():
    session = _FakeSession(rowcount=2)
    org, document = _uid(), _uid()

    removed = await ChunkRepository(session).delete_document_chunks(
        organisation_id=org, document_id=document
    )

    assert removed == 2
    _scope, delete = session.executed
    assert "document_id" in str(delete[0])
    assert {org, document} <= set(_where_values(delete[0]))


@pytest.mark.unit
@pytest.mark.security
async def test_deleting_an_organisation_filters_on_the_organisation_only():
    session = _FakeSession(rowcount=9)
    org = _uid()

    removed = await ChunkRepository(session).delete_org_chunks(organisation_id=org)

    assert removed == 9
    _scope, delete = session.executed
    sql = str(delete[0])
    assert "organisation_id" in sql
    assert "source_id" not in sql and "document_id" not in sql
    assert _where_values(delete[0]) == [org]


@pytest.mark.unit
@pytest.mark.security
async def test_orphan_cleanup_keeps_the_active_sources_and_removes_the_rest():
    session = _FakeSession(rowcount=3)
    org = _uid()
    first, second = sorted([_uid(), _uid()])

    removed = await ChunkRepository(session).delete_orphaned_chunks(
        organisation_id=org, active_source_ids=[second, first, first]
    )

    assert removed == 3
    _scope, delete = session.executed
    assert "NOT IN" in str(delete[0])
    values = _where_values(delete[0])
    assert org in values
    assert [first, second] in values  # de-duplicated and sorted


@pytest.mark.unit
@pytest.mark.security
async def test_orphan_cleanup_with_no_active_sources_clears_the_organisation():
    session = _FakeSession(rowcount=5)
    org = _uid()

    removed = await ChunkRepository(session).delete_orphaned_chunks(
        organisation_id=org, active_source_ids=[]
    )

    assert removed == 5
    _scope, delete = session.executed
    assert "source_id" not in str(delete[0])
    assert _where_values(delete[0]) == [org]


@pytest.mark.unit
@pytest.mark.security
@pytest.mark.parametrize(
    "call",
    [
        lambda repo, org, other: repo.delete_source_chunks(
            organisation_id=org, source_id=other
        ),
        lambda repo, org, other: repo.delete_document_chunks(
            organisation_id=org, document_id=other
        ),
        lambda repo, org, other: repo.delete_org_chunks(organisation_id=org),
        lambda repo, org, other: repo.delete_orphaned_chunks(
            organisation_id=org, active_source_ids=[other]
        ),
    ],
    ids=["source", "document", "organisation", "orphaned"],
)
async def test_deletes_refuse_to_run_outside_a_transaction(call):
    session = _FakeSession(in_transaction=False)
    with pytest.raises(RuntimeError, match=r"session\.begin"):
        await call(ChunkRepository(session), _uid(), _uid())
    assert session.executed == []


@pytest.mark.unit
@pytest.mark.security
async def test_a_delete_with_a_forged_organisation_id_is_refused():
    session = _FakeSession()
    with pytest.raises(ValueError, match="organisation_id"):
        await ChunkRepository(session).delete_org_chunks(organisation_id="1' OR '1'='1")
    assert session.executed == []
