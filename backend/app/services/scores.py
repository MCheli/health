"""Build an owner's series from the database, compute daily scores and store them."""

from __future__ import annotations

import statistics
import uuid
from collections import defaultdict
from collections.abc import Callable, Iterable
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
    ScoringConfig,
    utcnow,
)
from app.scoring.engine import Series, change_summary, compute_day
from app.scoring.movers import WINDOW_DAYS, ScoredDay, explain_change, periods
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


async def recent_movers(
    db: AsyncSession,
    owner_id: uuid.UUID,
    history: list[DailyScore],
    keys: Iterable[str],
    hide: Callable[[str], bool] = lambda key: False,
) -> dict | None:
    """What moved each score in `keys` over the last 7 scored days against the 7 before them
    (app.scoring.movers). None until there are 14 days in a row.

    A new scoring setup normally rescores every day. Where a day is still on another version, it is
    scored again here with the latest day's setup, and the difference is its own item, so a change
    of weights never shows up as a change in the person.
    """
    rows = history[-2 * WINDOW_DAYS :]
    if len(rows) < 2 * WINDOW_DAYS or (rows[-1].day - rows[0].day).days != 2 * WINDOW_DAYS - 1:
        return None
    version = rows[-1].config_version
    cfg = await db.scalar(
        select(ScoringConfig).where(ScoringConfig.owner_id == owner_id, ScoringConfig.version == version)
    )
    if cfg is None:
        return None
    details = {r.day: r.detail["scores"] for r in rows}
    other = [r for r in rows if r.config_version != version]
    if other:
        series = await load_series(db, owner_id)
        for r in other:
            adjustments = {k: s["adjustment"] for k, s in r.detail["scores"].items()}
            details[r.day] = compute_day(cfg.config, series, r.day, adjustments).as_dict()["scores"]
    out: dict = {"periods": periods(rows[-1].day)}
    for key in keys:
        extra = []
        if other:
            # Stored minus rescored: the part of each week's average that is the other setup.
            shift = [getattr(r, key) - details[r.day][key]["value"] for r in rows]
            points = (sum(shift[WINDOW_DAYS:]) - sum(shift[:WINDOW_DAYS])) / WINDOW_DAYS
            why = f"The scoring setup changed to version {version}, which counts the same readings differently."
            extra.append({"label": "New scoring setup", "points": points, "why": why, "kind": "scoring"})
        days = [ScoredDay(r.day, details[r.day][key], getattr(r, key)) for r in rows]
        out[key] = explain_change(days, float(cfg.config.get("floor", 20)), extra=extra, hide=hide)
    return out
