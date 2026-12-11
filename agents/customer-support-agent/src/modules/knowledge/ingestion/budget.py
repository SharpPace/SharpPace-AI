"""Daily embedding-token budget per organisation (P7-OD6 billing note).

Idempotent per job: the reservation's primary key is job_id. A transient retry
of the same job finds its reservation and returns True without charging again.

Concurrency: the daily counter row is locked with SELECT ... FOR UPDATE inside
the reservation transaction, so two jobs of one organisation cannot both pass
the limit check.

Not released on terminal failure in this version. A failed job keeps the tokens
it reserved. This is conservative and is listed as an open decision in F.4.
Purge removes an organisation's rows (delete_org_budget_rows, Task 7.09).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone

from sqlalchemy import delete, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.modules.knowledge.store.models import (
    EmbeddingTokenDay,
    EmbeddingTokenReservation,
)


def _uuid_text(value: object, field: str) -> str:
    try:
        return str(uuid.UUID(str(value)))
    except ValueError as exc:
        raise ValueError(f"{field} must be a UUID") from exc


async def reserve_embedding_tokens(
    engine: AsyncEngine,
    *,
    job_id: object,
    organisation_id: object,
    tokens: int,
    daily_limit: int,
    today: date | None = None,
) -> bool:
    """Reserve tokens for one job. Returns True if reserved (or already reserved
    for this job), False if the organisation's daily limit would be exceeded."""
    if tokens < 0:
        raise ValueError("tokens must be non-negative")
    if daily_limit < 0:
        raise ValueError("daily_limit must be non-negative")
    job = _uuid_text(job_id, "job_id")
    org = _uuid_text(organisation_id, "organisation_id")
    usage_date = today or datetime.now(timezone.utc).date()

    async with AsyncSession(engine, expire_on_commit=False) as session, session.begin():
        await session.execute(
            text("SELECT set_config('app.org_id', :org, true)"), {"org": org}
        )

        if await session.get(EmbeddingTokenReservation, job) is not None:
            return True  # idempotent redelivery: already charged

        await session.execute(
            insert(EmbeddingTokenDay)
            .values(organisation_id=org, usage_date=usage_date, tokens_reserved=0)
            .on_conflict_do_nothing(index_elements=["organisation_id", "usage_date"])
        )
        day = (
            await session.execute(
                select(EmbeddingTokenDay)
                .where(
                    EmbeddingTokenDay.organisation_id == org,
                    EmbeddingTokenDay.usage_date == usage_date,
                )
                .with_for_update()
            )
        ).scalar_one()

        if day.tokens_reserved + tokens > daily_limit:
            return False

        day.tokens_reserved += tokens
        session.add(
            EmbeddingTokenReservation(
                job_id=job,
                organisation_id=org,
                usage_date=usage_date,
                tokens=tokens,
            )
        )
        return True


async def delete_org_budget_rows(
    session: AsyncSession, *, organisation_id: object
) -> None:
    """Purge one organisation's budget rows (proposal F.4, Task 7.09).

    Runs inside the caller's transaction, with app.org_id set so RLS applies.
    Reservations are removed before the daily counters they refer to.
    """
    org = _uuid_text(organisation_id, "organisation_id")
    await session.execute(
        text("SELECT set_config('app.org_id', :org, true)"), {"org": org}
    )
    await session.execute(
        delete(EmbeddingTokenReservation).where(
            EmbeddingTokenReservation.organisation_id == org
        )
    )
    await session.execute(
        delete(EmbeddingTokenDay).where(EmbeddingTokenDay.organisation_id == org)
    )
