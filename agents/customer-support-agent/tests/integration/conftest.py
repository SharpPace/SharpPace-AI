"""Database fixtures for the AI-service vector store (Tasks 7.06/7.07, Appendix F).

The repository, isolation and budget tests need a real Postgres with pgvector:
RLS, the HNSW plan and row locks cannot be exercised with mocks (Appendix F.5).

The harness builds an isolated `sharppace_ai_test` database, runs the real
Alembic migration into it (in a subprocess, so its own asyncio.run does not
clash with the test event loop), and creates a dedicated non-superuser login
role. The RLS-alone gate must connect as that role because a superuser (the
Compose `POSTGRES_USER`) bypasses row-level security entirely.

If Postgres is not reachable (the Compose stack is down, or credentials are
absent), every DB test skips with a clear reason, so the default
`run-ai-tests.ps1` run (which starts no database) stays green.
"""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

AI_DIR = Path(__file__).resolve().parents[2]
REPO_ROOT = AI_DIR.parents[1]  # agents/customer-support-agent -> repo root
TEST_DB = "sharppace_ai_test"
PG_HOST = os.environ.get("AI_TEST_PG_HOST", "127.0.0.1")
PG_PORT = int(os.environ.get("AI_TEST_PG_PORT", "5433"))
RLS_ROLE = "rls_probe"
RLS_PASSWORD = "probe-pw"  # noqa: S105 (local test-only role)

_RLS_TABLES = (
    "knowledge_chunk, chunk_embedding, embedding_token_day, embedding_token_reservation"
)


def _creds() -> dict[str, str | None]:
    creds = {
        k: os.environ.get(k)
        for k in ("POSTGRES_USER", "POSTGRES_PASSWORD", "POSTGRES_DB")
    }
    env_file = REPO_ROOT / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            if key in creds and not creds[key]:
                creds[key] = value.strip().strip('"').strip("'")
    return creds


def _async_url(user: str, password: str, database: str) -> str:
    return f"postgresql+asyncpg://{user}:{password}@{PG_HOST}:{PG_PORT}/{database}"


@pytest.fixture(scope="session")
def pg_store() -> dict:
    """Build the test database once per session; return info or a skip reason."""
    creds = _creds()
    user, password = creds["POSTGRES_USER"], creds["POSTGRES_PASSWORD"]
    if not user or not password:
        return {
            "ok": False,
            "reason": "POSTGRES_USER/POSTGRES_PASSWORD not set in env or .env",
        }
    admin_db = creds["POSTGRES_DB"] or "postgres"
    conn_kwargs = {"user": user, "password": password, "host": PG_HOST, "port": PG_PORT}

    async def _recreate_database() -> None:
        import asyncpg

        conn = await asyncpg.connect(database=admin_db, **conn_kwargs)
        try:
            await conn.execute(f'DROP DATABASE IF EXISTS "{TEST_DB}" WITH (FORCE)')
            await conn.execute(f'CREATE DATABASE "{TEST_DB}"')
        finally:
            await conn.close()

    async def _create_role() -> None:
        import asyncpg

        conn = await asyncpg.connect(database=TEST_DB, **conn_kwargs)
        try:
            await conn.execute(
                "DO $$ BEGIN "
                f"IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '{RLS_ROLE}') "
                f"THEN CREATE ROLE {RLS_ROLE} LOGIN PASSWORD '{RLS_PASSWORD}'; END IF; "
                "END $$;"
            )
            await conn.execute(f"GRANT USAGE ON SCHEMA public TO {RLS_ROLE}")
            await conn.execute(f"GRANT SELECT ON {_RLS_TABLES} TO {RLS_ROLE}")
        finally:
            await conn.close()

    try:
        asyncio.run(_recreate_database())
    except Exception as exc:  # noqa: BLE001 - any connection/auth failure means skip
        return {
            "ok": False,
            "reason": f"cannot reach Postgres on {PG_HOST}:{PG_PORT}: {exc!r}",
        }

    env = os.environ.copy()
    env.update(
        {
            "AI_DATABASE_URL": _async_url(user, password, TEST_DB),
            "AI_INTERNAL_TOKEN": "integration-token-0123456789abcdef",
            "AI_BEDROCK_MODEL_ID": "us.anthropic.claude-sonnet-test-v1:0",
            "AI_BEDROCK_REGION": "eu-west-2",
        }
    )
    migrate = subprocess.run(
        [
            sys.executable,
            "-c",
            "from alembic.config import main; main(['-c', 'alembic.ini', 'upgrade', 'head'])",  # noqa: E501
        ],
        cwd=str(AI_DIR),
        env=env,
        capture_output=True,
        text=True,
    )
    if migrate.returncode != 0:
        return {
            "ok": False,
            "reason": f"alembic upgrade failed:\n{migrate.stdout}\n{migrate.stderr}",
        }

    try:
        asyncio.run(_create_role())
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "reason": f"RLS role setup failed: {exc!r}"}

    return {
        "ok": True,
        "admin_url": _async_url(user, password, TEST_DB),
        "rls_url": _async_url(RLS_ROLE, RLS_PASSWORD, TEST_DB),
    }


@pytest.fixture
async def db_engine(pg_store: dict):
    """Superuser engine against the clean test database (RLS is bypassed for setup)."""
    if not pg_store["ok"]:
        pytest.skip(pg_store["reason"])
    engine = create_async_engine(pg_store["admin_url"], poolclass=NullPool)
    async with engine.begin() as conn:
        await conn.execute(text(f"TRUNCATE {_RLS_TABLES} RESTART IDENTITY CASCADE"))
    yield engine
    await engine.dispose()


@pytest.fixture
async def db_session(db_engine):
    maker = async_sessionmaker(db_engine, expire_on_commit=False, class_=AsyncSession)
    async with maker() as session:
        yield session


@pytest.fixture
async def rls_engine(pg_store: dict):
    """Engine connected as the non-superuser role, so RLS actually applies."""
    if not pg_store["ok"]:
        pytest.skip(pg_store["reason"])
    engine = create_async_engine(pg_store["rls_url"], poolclass=NullPool)
    yield engine
    await engine.dispose()
