"""Read endpoints for the pages: overview (Home), physical, mental, one day, the method.

Each takes ?owner=<id> (default: your own data, or the first owner who shared with you) and
returns only what that access allows. Viewers' visits are logged for the owner's People page.
The AI's evidence and the room-tidiness and transcript numbers are owner-only.
"""

from __future__ import annotations

import copy
import statistics
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.dependencies import get_access, get_current_user, local_today, log_visit
from app.models import (
    AIRating,
    AIReview,
    BloodPressureReading,
    CheckIn,
    DailyMetric,
    DailyScore,
    MoodEntry,
    ScoringConfig,
    User,
)
from app.scoring.engine import change_summary, rolling_mean
from app.services.access import Access
from app.services.configs import active_config
from app.services.scores import recent_movers

router = APIRouter()

PHYSICAL_METRICS = {
    "steps", "distance_km", "flights", "active_kcal", "exercise_min", "stand_hours", "daylight_min",
    "resting_hr", "walking_hr", "hrv_sdnn", "hrv_rmssd", "spo2", "respiratory_rate", "wrist_temp_delta",
    "weight_lb", "body_fat_pct", "bmi", "lean_mass_lb", "vo2_max", "six_minute_walk_m", "sleep_hours",
    "workouts", "workout_min", "strength_sessions", "first_movement_min", "last_movement_min",
    "watch_worn", "mindful_min", "in_bed_hours", "bedtime_min", "wake_min", "outside_min",
}  # fmt: skip
MENTAL_METRICS = {
    "msg_messages", "msg_people", "msg_two_way", "msg_sent_share", "msg_direct_conversations",
    "msg_group_conversations", "away_hours", "named_place_hours", "presence_hours", "screen_min",
    "late_screen_min", "tasks_created", "tasks_completed", "tasks_canceled", "tasks_pushed",
    "tasks_open_personal", "daylight_min", "steps", "first_movement_min", "outing_hours", "outside_min",
    "outside_daylight_min", "outside_walk_min", "outside_home_min", "outside_workout_min", "in_bed_hours",
    "bedtime_min", "wake_min", "chores_open", "chores_oldest_days",
    "chores_waiting_days",
}  # fmt: skip
OWNER_ONLY_METRICS = {
    "speech_lines", "speech_minutes", "named_place_hours", "chores_open", "chores_oldest_days", "chores_waiting_days",
}  # fmt: skip
# Inputs only the owner sees behind a mental part (by key prefix).
OWNER_ONLY_INPUTS = ("ai_", "tidiness", "places", "open_chores", "chore_days")


def _score_block(history: list[DailyScore], key: str, day: date) -> dict | None:
    if not history:
        return None
    latest = history[-1]
    points = [(h.day, getattr(h, key)) for h in history]
    cov_points = [(h.day, getattr(h, f"{key}_coverage")) for h in history]
    cov7 = rolling_mean(cov_points, latest.day)
    return {
        "day": latest.day.isoformat(),
        "value": round(getattr(latest, key), 1),
        "coverage": round(getattr(latest, f"{key}_coverage") * 100, 1),
        "coverage_avg7": None if cov7 is None else round(cov7 * 100, 1),
        **change_summary(points, latest.day),
    }


def _avg7_series(history: list[DailyScore], key: str) -> list[float | None]:
    vals = [getattr(h, key) for h in history]
    out: list[float | None] = []
    for i in range(len(vals)):
        window = vals[max(0, i - 6) : i + 1]
        out.append(round(statistics.fmean(window), 2))
    return out


def _filter_detail(detail: dict, access: Access) -> dict:
    """Drop what this viewer may not see from a stored score detail."""
    detail = copy.deepcopy(detail)
    scores = detail.get("scores", {})
    if not (access.physical_score or access.physical_details):
        scores.pop("physical", None)
    elif not access.physical_details and "physical" in scores:
        scores["physical"].pop("components", None)
    if not (access.mental_score or access.mental_details):
        scores.pop("mental", None)
    elif "mental" in scores:
        if not access.mental_details:
            scores["mental"].pop("components", None)
        elif not access.is_self:
            for comp in scores["mental"].get("components", []):
                comp["inputs"] = [i for i in comp.get("inputs", []) if not i["key"].startswith(OWNER_ONLY_INPUTS)]
    return detail


async def _history(db: AsyncSession, owner_id, start: date | None = None) -> list[DailyScore]:
    q = select(DailyScore).where(DailyScore.owner_id == owner_id)
    if start:
        q = q.where(DailyScore.day >= start)
    return list(await db.scalars(q.order_by(DailyScore.day)))


async def _recent_history(db: AsyncSession, owner_id, n: int = 120) -> list[DailyScore]:
    """The latest n scored days (whatever their date), oldest first."""
    rows = list(
        await db.scalars(
            select(DailyScore).where(DailyScore.owner_id == owner_id).order_by(DailyScore.day.desc()).limit(n)
        )
    )
    return rows[::-1]


async def _series(db: AsyncSession, owner_id, metrics: set[str], start: date) -> dict[str, list]:
    rows = await db.execute(
        select(DailyMetric.metric, DailyMetric.day, DailyMetric.value)
        .where(DailyMetric.owner_id == owner_id, DailyMetric.metric.in_(metrics), DailyMetric.day >= start)
        .order_by(DailyMetric.day)
    )
    out: dict[str, list] = {m: [] for m in sorted(metrics)}
    for metric, day, value in rows:
        out[metric].append([day.isoformat(), round(value, 3)])
    return out


def _latest_components(history: list[DailyScore], key: str, access: Access) -> list[dict]:
    if not history:
        return []
    detail = _filter_detail(history[-1].detail, access)
    return detail.get("scores", {}).get(key, {}).get("components", [])


@router.get("/overview")
async def overview(
    access: Access = Depends(get_access),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await log_visit(db, access, user, "home")
    today = local_today()
    history = await _history(db, access.owner_id)
    configs = list(
        await db.execute(
            select(ScoringConfig.version, ScoringConfig.activated_at)
            .where(ScoringConfig.owner_id == access.owner_id, ScoringConfig.activated_at.is_not(None))
            .order_by(ScoringConfig.version)
        )
    )
    show_p = access.physical_score or access.physical_details
    show_m = access.mental_score or access.mental_details
    p_avg = _avg7_series(history, "physical") if show_p else []
    m_avg = _avg7_series(history, "mental") if show_m else []
    points = []
    for i, h in enumerate(history):
        row: dict = {"day": h.day.isoformat(), "config_version": h.config_version}
        if show_p:
            row.update(
                physical=round(h.physical, 1),
                physical_avg7=p_avg[i],
                physical_coverage=round(h.physical_coverage * 100, 1),
            )
        if show_m:
            row.update(
                mental=round(h.mental, 1), mental_avg7=m_avg[i], mental_coverage=round(h.mental_coverage * 100, 1)
            )
        points.append(row)
    version_changes = []
    prev = None
    for h in history:
        if prev is not None and h.config_version != prev:
            version_changes.append({"day": h.day.isoformat(), "version": h.config_version})
        prev = h.config_version
    summary = None
    if access.is_self or access.mental_details:
        review = await db.scalar(
            select(AIReview).where(AIReview.owner_id == access.owner_id).order_by(AIReview.day.desc()).limit(1)
        )
        if review is not None:
            summary = {"day": review.day.isoformat(), "text": review.summary, "model": review.model}
    # What moved the scores names the readings behind them, so it follows the details switches.
    detail_keys = [k for k in ("physical", "mental") if getattr(access, f"{k}_details")]
    movers = await recent_movers(
        db,
        access.owner_id,
        history,
        detail_keys,
        hide=lambda key: not access.is_self and key.startswith(OWNER_ONLY_INPUTS),
    )
    mood_count = await db.scalar(select(MoodEntry.id).where(MoodEntry.owner_id == access.owner_id).limit(1))
    return {
        "access": access.as_dict(),
        "today": today.isoformat(),
        "physical": _score_block(history, "physical", today) if show_p else None,
        "mental": _score_block(history, "mental", today) if show_m else None,
        "history": points,
        "config_versions": [{"version": v, "activated_at": a.isoformat()} for v, a in configs],
        "version_changes": version_changes,
        "summary": summary,
        "movers": movers if detail_keys else None,
        "mood_logged": mood_count is not None,
    }


@router.get("/physical")
async def physical(
    days: int = Query(default=400, ge=7, le=3650),
    access: Access = Depends(get_access),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    if not access.physical_details:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Physical details aren't shared with you")
    await log_visit(db, access, user, "physical")
    today = local_today()
    start = today - timedelta(days=days)
    history = await _recent_history(db, access.owner_id)
    bp = await db.scalars(
        select(BloodPressureReading)
        .where(BloodPressureReading.owner_id == access.owner_id, BloodPressureReading.day >= start)
        .order_by(BloodPressureReading.taken_at)
    )
    return {
        "access": access.as_dict(),
        "score": _score_block(history, "physical", today),
        "components": _latest_components(history, "physical", access),
        "series": await _series(db, access.owner_id, PHYSICAL_METRICS, start),
        "bp": [
            {
                "taken_at": r.taken_at.isoformat(),
                "day": r.day.isoformat(),
                "systolic": r.systolic,
                "diastolic": r.diastolic,
            }
            for r in bp
        ],
    }


@router.get("/mental")
async def mental(
    days: int = Query(default=400, ge=7, le=3650),
    access: Access = Depends(get_access),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    if not access.mental_details:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Mental details aren't shared with you")
    await log_visit(db, access, user, "mental")
    today = local_today()
    start = today - timedelta(days=days)
    history = await _recent_history(db, access.owner_id)
    metrics = MENTAL_METRICS if access.is_self else MENTAL_METRICS - OWNER_ONLY_METRICS
    moods = await db.scalars(
        select(MoodEntry)
        .where(MoodEntry.owner_id == access.owner_id, MoodEntry.day >= start)
        .order_by(MoodEntry.taken_at)
    )
    checks = await db.scalars(
        select(CheckIn).where(CheckIn.owner_id == access.owner_id, CheckIn.day >= start).order_by(CheckIn.day)
    )
    out = {
        "access": access.as_dict(),
        "score": _score_block(history, "mental", today),
        "components": _latest_components(history, "mental", access),
        "series": await _series(db, access.owner_id, metrics, start),
        "moods": [
            {
                "taken_at": m.taken_at.isoformat(),
                "day": m.day.isoformat(),
                "kind": m.kind,
                "valence": m.valence,
                "labels": m.labels,
            }
            for m in moods
        ],
        "checkins": [{"day": c.day.isoformat(), "score": c.score} for c in checks],
        "ai_ratings": [],
    }
    out["mood_logged"] = bool(out["moods"])
    if access.is_self:
        ratings = await db.scalars(
            select(AIRating)
            .where(AIRating.owner_id == access.owner_id, AIRating.day >= today - timedelta(days=30))
            .order_by(AIRating.day.desc())
        )
        out["ai_ratings"] = [
            {
                "day": r.day.isoformat(),
                "component": r.component,
                "value": r.value,
                "evidence": r.evidence,
                "model": r.model,
            }
            for r in ratings
        ]
    return out


@router.get("/day/{day}")
async def day_view(
    day: date,
    access: Access = Depends(get_access),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await log_visit(db, access, user, f"day {day.isoformat()}")
    score = await db.scalar(select(DailyScore).where(DailyScore.owner_id == access.owner_id, DailyScore.day == day))
    allowed: set[str] = set()
    if access.physical_details:
        allowed |= PHYSICAL_METRICS
    if access.mental_details:
        allowed |= MENTAL_METRICS if access.is_self else MENTAL_METRICS - OWNER_ONLY_METRICS
    if access.is_self:
        allowed |= OWNER_ONLY_METRICS
    rows = await db.execute(
        select(DailyMetric.metric, DailyMetric.value, DailyMetric.source).where(
            DailyMetric.owner_id == access.owner_id, DailyMetric.day == day
        )
    )
    metrics = [{"metric": m, "value": round(v, 3), "source": s} for m, v, s in rows if m in allowed]
    out: dict = {
        "access": access.as_dict(),
        "day": day.isoformat(),
        "metrics": sorted(metrics, key=lambda r: (r["source"], r["metric"])),
        "score": None,
        "bp": [],
        "moods": [],
        "checkins": [],
        "ai_ratings": [],
        "review": None,
    }
    if score is not None:
        out["score"] = {"config_version": score.config_version, **_filter_detail(score.detail, access)}
    if access.physical_details:
        bp = await db.scalars(
            select(BloodPressureReading).where(
                BloodPressureReading.owner_id == access.owner_id, BloodPressureReading.day == day
            )
        )
        out["bp"] = [{"taken_at": r.taken_at.isoformat(), "systolic": r.systolic, "diastolic": r.diastolic} for r in bp]
    if access.mental_details:
        moods = await db.scalars(select(MoodEntry).where(MoodEntry.owner_id == access.owner_id, MoodEntry.day == day))
        out["moods"] = [
            {"taken_at": m.taken_at.isoformat(), "kind": m.kind, "valence": m.valence, "labels": m.labels}
            for m in moods
        ]
        checks = await db.scalars(select(CheckIn).where(CheckIn.owner_id == access.owner_id, CheckIn.day == day))
        out["checkins"] = [{"score": c.score} for c in checks]
        review = await db.scalar(select(AIReview).where(AIReview.owner_id == access.owner_id, AIReview.day == day))
        if review is not None:
            out["review"] = {
                "summary": review.summary,
                "physical_adjustment": review.physical_adjustment,
                "mental_adjustment": review.mental_adjustment,
                "reason": review.reason if access.is_self else "",
                "model": review.model,
            }
    if access.is_self:
        ratings = await db.scalars(select(AIRating).where(AIRating.owner_id == access.owner_id, AIRating.day == day))
        out["ai_ratings"] = [
            {
                "component": r.component,
                "value": r.value,
                "evidence": r.evidence,
                "rubric_version": r.rubric_version,
                "model": r.model,
            }
            for r in ratings
        ]
    return out


@router.get("/method")
async def method(
    access: Access = Depends(get_access),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """The active scoring config, for "How the score works". Owner-set targets are hidden from
    viewers."""
    cfg = await active_config(db, access.owner_id)
    config = copy.deepcopy(cfg.config)
    if not access.is_self:
        for s in config.get("scores", []):
            for c in s.get("components", []):
                for i in c.get("inputs", []):
                    if i.get("score", {}).get("type") == "distance_to_target":
                        i["score"]["target"] = None
    return {"version": cfg.version, "note": cfg.note if access.is_self else "", "config": config}
