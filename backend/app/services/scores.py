"""Build an owner's series from the database, compute daily scores and store them."""

from __future__ import annotations

import statistics
import uuid
from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    AIRating,
    AIReview,
    BloodPressureReading,
    CheckIn,
    DailyMetric,
    DailyScore,
    MoodEntry,
    utcnow,
)
from app.scoring.engine import Series, change_summary, compute_day
from app.services.configs import active_config

# Recomputed every night: late data (blood pressure apps, the phone's sync) lands up to two
# weeks after the day.
RECOMPUTE_DAYS = 14


def _daily_mean(rows) -> dict[date, float]:
    by_day: dict[date, list[float]] = defaultdict(list)
    for d, v in rows:
        by_day[d].append(float(v))
    return {d: statistics.fmean(vs) for d, vs in by_day.items()}


async def load_series(db: AsyncSession, owner_id: uuid.UUID) -> dict[str, list[tuple[date, float]]]:
    """Every metric the scoring config can name, as sorted (day, value) lists."""
    out: dict[str, dict[date, float]] = defaultdict(dict)
    for day, metric, value in await db.execute(
        select(DailyMetric.day, DailyMetric.metric, DailyMetric.value).where(DailyMetric.owner_id == owner_id)
    ):
        out[metric][day] = value
    bp = (
        await db.execute(
            select(BloodPressureReading.day, BloodPressureReading.systolic, BloodPressureReading.diastolic).where(
                BloodPressureReading.owner_id == owner_id
            )
        )
    ).all()
    out["bp_systolic"] = _daily_mean((d, s) for d, s, _ in bp)
    out["bp_diastolic"] = _daily_mean((d, di) for d, _, di in bp)
    moods = (await db.execute(select(MoodEntry.day, MoodEntry.valence).where(MoodEntry.owner_id == owner_id))).all()
    out["mood_valence"] = _daily_mean(moods)
    checks = (
        await db.execute(select(CheckIn.day, CheckIn.score).where(CheckIn.owner_id == owner_id, CheckIn.kind == "who5"))
    ).all()
    out["who5"] = _daily_mean(checks)
    for day, component, value in await db.execute(
        select(AIRating.day, AIRating.component, AIRating.value).where(AIRating.owner_id == owner_id)
    ):
        out[f"ai:{component}"][day] = value
    return {k: sorted(v.items()) for k, v in out.items() if v}


async def first_data_day(db: AsyncSession, owner_id: uuid.UUID) -> date | None:
    return await db.scalar(
        select(DailyMetric.day).where(DailyMetric.owner_id == owner_id).order_by(DailyMetric.day).limit(1)
    )


async def recompute(db: AsyncSession, owner_id: uuid.UUID, start: date, end: date, series: Series | None = None) -> int:
    """Compute and upsert daily scores for start..end with the active config. Returns days done."""
    cfg = await active_config(db, owner_id)
    series = series if series is not None else await load_series(db, owner_id)
    reviews = {
        r.day: r
        for r in await db.scalars(
            select(AIReview).where(AIReview.owner_id == owner_id, AIReview.day >= start, AIReview.day <= end)
        )
    }
    rows = []
    day = start
    while day <= end:
        review = reviews.get(day)
        adjustments = {"physical": review.physical_adjustment, "mental": review.mental_adjustment} if review else None
        result = compute_day(cfg.config, series, day, adjustments)
        p, m = result.scores["physical"], result.scores["mental"]
        rows.append(
            {
                "owner_id": owner_id,
                "day": day,
                "config_version": cfg.version,
                "physical": round(p.value, 2),
                "mental": round(m.value, 2),
                "physical_coverage": round(p.coverage, 4),
                "mental_coverage": round(m.coverage, 4),
                "detail": result.as_dict(),
                "computed_at": utcnow(),
            }
        )
        day += timedelta(days=1)
    for i in range(0, len(rows), 200):
        chunk = rows[i : i + 200]
        stmt = insert(DailyScore).values(chunk)
        stmt = stmt.on_conflict_do_update(
            index_elements=[DailyScore.owner_id, DailyScore.day],
            set_={c: stmt.excluded[c] for c in chunk[0] if c not in ("owner_id", "day")},
        )
        await db.execute(stmt)
    return len(rows)


async def recompute_recent(db: AsyncSession, owner_id: uuid.UUID, today: date, days: int = RECOMPUTE_DAYS) -> int:
    first = await first_data_day(db, owner_id)
    if first is None:
        return 0
    return await recompute(db, owner_id, max(first, today - timedelta(days=days - 1)), today)


async def recompute_all(db: AsyncSession, owner_id: uuid.UUID, today: date) -> int:
    first = await first_data_day(db, owner_id)
    if first is None:
        return 0
    await db.execute(delete(DailyScore).where(DailyScore.owner_id == owner_id, DailyScore.day < first))
    return await recompute(db, owner_id, first, today)


async def score_history(db: AsyncSession, owner_id: uuid.UUID, start: date | None = None) -> list[DailyScore]:
    q = select(DailyScore).where(DailyScore.owner_id == owner_id)
    if start:
        q = q.where(DailyScore.day >= start)
    return list(await db.scalars(q.order_by(DailyScore.day)))


def summarize(history: list[DailyScore], key: str, day: date) -> dict:
    points = [(h.day, getattr(h, key)) for h in history]
    return change_summary(points, day)
