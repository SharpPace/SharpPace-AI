"""Initial AI-service knowledge store: chunks, embeddings, budget, RLS (reviewed §6.2).

revision = "0001_knowledge_store"
down_revision = None
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import VECTOR
from sqlalchemy.dialects import postgresql

revision = "0001_knowledge_store"
down_revision = None
branch_labels = None
depends_on = None

_RLS_TABLES = (
    "knowledge_chunk",
    "chunk_embedding",
    "embedding_token_day",
    "embedding_token_reservation",
)


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    op.create_table(
        "knowledge_chunk",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("organisation_id", postgresql.UUID(as_uuid=False), nullable=False),
        sa.Column("knowledge_base_id", postgresql.UUID(as_uuid=False), nullable=False),
        sa.Column("source_id", postgresql.UUID(as_uuid=False), nullable=False),
        sa.Column("document_id", postgresql.UUID(as_uuid=False), nullable=True),
        sa.Column("processing_version", sa.Integer(), nullable=False),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column(
            "chunker_version", sa.String(length=32), nullable=False, server_default="v1"
        ),
        sa.Column(
            "heading_path",
            postgresql.ARRAY(sa.Text()),
            nullable=False,
            server_default="{}",
        ),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column(
            "content_tsv",
            postgresql.TSVECTOR(),
            sa.Computed("to_tsvector('english', content)", persisted=True),
        ),
        sa.Column("content_sha256", sa.String(length=64), nullable=False),
        sa.Column("token_count", sa.Integer(), nullable=False),
        sa.Column(
            "citation",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "processing_version >= 1", name="knowledge_chunk_version_ge_1"
        ),
        sa.CheckConstraint("chunk_index >= 0", name="knowledge_chunk_index_ge_0"),
        sa.CheckConstraint("token_count >= 0", name="knowledge_chunk_tokens_ge_0"),
        sa.UniqueConstraint(
            "organisation_id",
            "source_id",
            "processing_version",
            "chunk_index",
            name="uq_knowledge_chunk_identity",
        ),
    )
    op.create_index(
        "ix_knowledge_chunk_tenant_source",
        "knowledge_chunk",
        ["organisation_id", "source_id", "processing_version"],
    )
    op.create_index(
        "ix_knowledge_chunk_tenant_sha",
        "knowledge_chunk",
        ["organisation_id", "content_sha256"],
    )
    op.create_index(
        "ix_knowledge_chunk_tsv",
        "knowledge_chunk",
        ["content_tsv"],
        postgresql_using="gin",
    )

    op.create_table(
        "chunk_embedding",
        sa.Column("chunk_id", sa.BigInteger(), nullable=False),
        sa.Column("model_key", sa.String(length=100), nullable=False),
        sa.Column("organisation_id", postgresql.UUID(as_uuid=False), nullable=False),
        sa.Column("knowledge_base_id", postgresql.UUID(as_uuid=False), nullable=False),
        sa.Column("embedding", VECTOR(1024), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["chunk_id"],
            ["knowledge_chunk.id"],
            ondelete="CASCADE",
            name="fk_chunk_embedding_chunk_id_knowledge_chunk",
        ),
        sa.PrimaryKeyConstraint("chunk_id", "model_key", name="pk_chunk_embedding"),
    )
    op.create_index(
        "ix_chunk_embedding_scope",
        "chunk_embedding",
        ["organisation_id", "knowledge_base_id", "model_key"],
    )
    # One non-partial HNSW index (P7-OD7).
    op.execute(
        "CREATE INDEX ix_chunk_embedding_hnsw ON chunk_embedding "
        "USING hnsw (embedding vector_cosine_ops) WITH (m = 16, ef_construction = 64)"
    )

    op.create_table(
        "embedding_token_day",
        sa.Column("organisation_id", postgresql.UUID(as_uuid=False), nullable=False),
        sa.Column("usage_date", sa.Date(), nullable=False),
        sa.Column(
            "tokens_reserved", sa.BigInteger(), nullable=False, server_default="0"
        ),
        sa.CheckConstraint("tokens_reserved >= 0", name="embedding_token_day_nonneg"),
        sa.PrimaryKeyConstraint(
            "organisation_id", "usage_date", name="pk_embedding_token_day"
        ),
    )
    op.create_table(
        "embedding_token_reservation",
        sa.Column("job_id", postgresql.UUID(as_uuid=False), nullable=False),
        sa.Column("organisation_id", postgresql.UUID(as_uuid=False), nullable=False),
        sa.Column("usage_date", sa.Date(), nullable=False),
        sa.Column("tokens", sa.BigInteger(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint("tokens >= 0", name="embedding_token_res_nonneg"),
        sa.PrimaryKeyConstraint("job_id", name="pk_embedding_token_reservation"),
    )
    op.create_index(
        "ix_embedding_token_res_scope",
        "embedding_token_reservation",
        ["organisation_id", "usage_date"],
    )

    # Row-level security on every AI-owned table (RR-A). The policy reads the
    # per-transaction app.org_id set by the repository and the budget module.
    for table in _RLS_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY {table}_org_isolation ON {table} "
            "USING (organisation_id = current_setting('app.org_id', true)::uuid) "
            "WITH CHECK (organisation_id = current_setting('app.org_id', true)::uuid)"
        )


def downgrade() -> None:
    for table in _RLS_TABLES:
        op.execute(f"DROP POLICY IF EXISTS {table}_org_isolation ON {table}")
    op.drop_table("embedding_token_reservation")
    op.drop_table("embedding_token_day")
    op.drop_index("ix_chunk_embedding_hnsw", table_name="chunk_embedding")
    op.drop_table("chunk_embedding")
    op.drop_table("knowledge_chunk")
    # The vector extension is left in place; other objects may depend on it.
