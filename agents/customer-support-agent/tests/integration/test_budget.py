"""Task 7.06 — daily embedding-token budget (Appendix F.3 / F.5).

The reservation is idempotent per job (its primary key is the job id), bounded
by the organisation's daily limit, isolated per organisation and per UTC day,
and safe under concurrency (the day row is locked FOR UPDATE), so two jobs can
never both pass a limit they would jointly exceed.
"""

from __future__ import annotations

import asyncio
import datetime
import uuid

import pytest
from sqlalchemy import text

from src.modules.knowledge.ingestion.budget import reserve_embedding_tokens

pytestmark = pytest.mark.integration

DAY = datetime.date(2026, 1, 1)
NEXT_DAY = datetime.date(2026, 1, 2)


def _uid() -> str:
    return str(uuid.uuid4())


async def _day_tokens(engine, org: str, day: datetime.date) -> int:
    async with engine.begin() as conn:
        value = (
            await conn.execute(
                text(
                    "SELECT tokens_reserved FROM embedding_token_day "
                    "WHERE organisation_id = :o AND usage_date = :d"
                ),
                {"o": org, "d": day},
            )
        ).scalar_one_or_none()
    return value or 0


async def test_refuses_over_limit(db_engine):
    org = _uid()
    assert await reserve_embedding_tokens(
        db_engine,
        job_id=_uid(),
        organisation_id=org,
        tokens=60,
        daily_limit=100,
        today=DAY,
    )
    assert not await reserve_embedding_tokens(
        db_engine,
        job_id=_uid(),
        organisation_id=org,
        tokens=60,
        daily_limit=100,
        today=DAY,
    )
    assert (
        await _day_tokens(db_engine, org, DAY) == 60
    )  # the refused job charged nothing


async def test_idempotent_per_job(db_engine):
    org, job = _uid(), _uid()
    assert await reserve_embedding_tokens(
        db_engine,
        job_id=job,
        organisation_id=org,
        tokens=50,
        daily_limit=100,
        today=DAY,
    )
    assert await reserve_embedding_tokens(
        db_engine,
        job_id=job,
        organisation_id=org,
        tokens=50,
        daily_limit=100,
        today=DAY,
    )
    assert await _day_tokens(db_engine, org, DAY) == 50  # charged once, not twice


async def test_isolated_by_org_and_day(db_engine):
    org_a, org_b = _uid(), _uid()
    assert await reserve_embedding_tokens(
        db_engine,
        job_id=_uid(),
        organisation_id=org_a,
        tokens=80,
        daily_limit=100,
        today=DAY,
    )
    assert await reserve_embedding_tokens(
        db_engine,
        job_id=_uid(),
        organisation_id=org_b,
        tokens=80,
        daily_limit=100,
        today=DAY,
    )
    assert await reserve_embedding_tokens(
        db_engine,
        job_id=_uid(),
        organisation_id=org_a,
        tokens=80,
        daily_limit=100,
        today=NEXT_DAY,
    )
    assert await _day_tokens(db_engine, org_a, DAY) == 80
    assert await _day_tokens(db_engine, org_b, DAY) == 80
    assert await _day_tokens(db_engine, org_a, NEXT_DAY) == 80


async def test_concurrent_reservations_respect_limit(db_engine):
    org = _uid()
    results = await asyncio.gather(
        reserve_embedding_tokens(
            db_engine,
            job_id=_uid(),
            organisation_id=org,
            tokens=60,
            daily_limit=100,
            today=DAY,
        ),
        reserve_embedding_tokens(
            db_engine,
            job_id=_uid(),
            organisation_id=org,
            tokens=60,
            daily_limit=100,
            today=DAY,
        ),
    )
    assert sorted(results) == [False, True]  # exactly one may pass
    assert await _day_tokens(db_engine, org, DAY) == 60
