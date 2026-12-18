"""Import the raw daily dumps for one owner, then recompute their scores.

    python -m app.importer --raw /raw --owner owner@example.com [--all | --days 30]

Reads (read-only) iphone-health, mac-mini and house-transcripts under --raw. Each day's numbers
replace that day's earlier import for the same source, so a re-run is safe and late data (the
phone syncs late, blood pressure apps write days later) lands on the next run.
"""

from __future__ import annotations

import json
import logging
import uuid
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.importer import readers
from app.models import AIRating, BloodPressureReading, DailyMetric, ImportRun, MoodEntry, User, utcnow
from app.services import scores
from app.services.access import normalize_email

logger = logging.getLogger("health.importer")

# The chore tracker's daily camera pass rates each room; its average is the Home AI rating.
TIDINESS_COMPONENT = "home"
TIDINESS_SOURCE = "chore-tracker"  # stored as the rating's model, shown as its source


@dataclass
class ImportOptions:
    raw: Path
    owner_email: str
    since: date | None = None  # first day to import (None: the first Apple Health day)
    until: date | None = None
    ha_person: str | None = None  # Home Assistant person entity; no presence data without it
    ha_exclude_places: tuple[str, ...] = ("work",)
    timezone: str = "America/New_York"


@dataclass
class ImportStats:
    days_seen: int = 0
    days_with_health: int = 0
    metric_rows: int = 0
    bp_readings: int = 0
    mood_entries: int = 0
    ai_ratings: int = 0
    sources: dict[str, int] = field(default_factory=dict)
    metrics_with_data: set[str] = field(default_factory=set)

    def as_dict(self) -> dict:
        return {
            "days_seen": self.days_seen,
            "days_with_health": self.days_with_health,
            "metric_rows": self.metric_rows,
            "bp_readings": self.bp_readings,
            "mood_entries": self.mood_entries,
            "ai_ratings": self.ai_ratings,
            "days_by_source": dict(sorted(self.sources.items())),
            "metrics_with_data": len(self.metrics_with_data),
        }


def _day_dir(root: Path, day: date) -> Path:
    return root / f"{day.year:04d}" / day.isoformat()


def _load_json(path: Path) -> dict | None:
    try:
        with path.open(encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError, PermissionError, json.JSONDecodeError, UnicodeDecodeError:
        return None
    return data if isinstance(data, dict) else None


def source_ok(manifest: dict | None, name: str) -> bool:
    """Whether a mac-mini source was collected that day (ok or empty). An unavailable or failed
    source is no data, so it doesn't read as a day of zero messages."""
    if manifest is None:
        return True  # older days have no manifest entry per source
    status = ((manifest.get("sources") or {}).get(name) or {}).get("status")
    return status in (None, "ok", "empty")


def first_health_day(raw: Path) -> date | None:
    root = raw / "iphone-health"
    days = sorted(p.parent.name for p in root.glob("*/*/health.json"))
    for d in days:
        try:
            return date.fromisoformat(d)
        except ValueError:
            continue
    return None


async def owner_user(db: AsyncSession, email: str) -> User:
    email = normalize_email(email)
    user = await db.scalar(select(User).where(User.email == email))
    if user is None:
        user = User(email=email)
        db.add(user)
        await db.flush()
    return user


async def _replace_metrics(
    db: AsyncSession, owner_id: uuid.UUID, day: date, source: str, metrics: dict[str, float], stats: ImportStats
) -> None:
    await db.execute(
        delete(DailyMetric).where(
            DailyMetric.owner_id == owner_id, DailyMetric.day == day, DailyMetric.source == source
        )
    )
    if not metrics:
        return
    rows = [
        {"owner_id": owner_id, "day": day, "metric": k, "value": float(v), "source": source, "updated_at": utcnow()}
        for k, v in metrics.items()
    ]
    stmt = insert(DailyMetric).values(rows)
    stmt = stmt.on_conflict_do_update(
        index_elements=[DailyMetric.owner_id, DailyMetric.day, DailyMetric.metric],
        set_={"value": stmt.excluded.value, "source": stmt.excluded.source, "updated_at": stmt.excluded.updated_at},
    )
    await db.execute(stmt)
    stats.metric_rows += len(rows)
    stats.sources[source] = stats.sources.get(source, 0) + 1
    stats.metrics_with_data.update(metrics)


async def _store_tidiness(
    db: AsyncSession, owner_id: uuid.UUID, day: date, rating: readers.TidinessRating, stats: ImportStats
) -> None:
    """Upsert the day's Home rating from the chore tracker. Evidence is the room count only."""
    stmt = insert(AIRating).values(
        owner_id=owner_id,
        day=day,
        component=TIDINESS_COMPONENT,
        value=round(rating.value, 1),
        evidence=f"{rating.rooms} room{'s' if rating.rooms != 1 else ''} rated",
        rubric_version=rating.rubric_version,
        model=TIDINESS_SOURCE,
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=[AIRating.owner_id, AIRating.day, AIRating.component],
        set_={k: stmt.excluded[k] for k in ("value", "evidence", "rubric_version", "model")},
    )
    await db.execute(stmt)
    stats.ai_ratings += 1
    stats.sources[TIDINESS_SOURCE] = stats.sources.get(TIDINESS_SOURCE, 0) + 1


async def import_day(db: AsyncSession, owner_id: uuid.UUID, day: date, opts: ImportOptions, stats: ImportStats) -> None:
    tz = ZoneInfo(opts.timezone)
    raw = opts.raw
    stats.days_seen += 1

    health = _load_json(_day_dir(raw / "iphone-health", day) / "health.json")
    if health is not None:
        parsed = readers.read_health(day, health, tz)
        stats.days_with_health += 1
        await _replace_metrics(db, owner_id, day, "apple_health", parsed.metrics, stats)
        await db.execute(
            delete(BloodPressureReading).where(
                BloodPressureReading.owner_id == owner_id, BloodPressureReading.day == day
            )
        )
        for r in parsed.bp:
            stmt = insert(BloodPressureReading).values(
                owner_id=owner_id,
                day=day,
                taken_at=readers.utc(r.taken_at),
                systolic=r.systolic,
                diastolic=r.diastolic,
                pulse=r.pulse,
                device=r.device,
            )
            await db.execute(stmt.on_conflict_do_nothing())
            stats.bp_readings += 1
        if parsed.moods:
            await db.execute(delete(MoodEntry).where(MoodEntry.owner_id == owner_id, MoodEntry.day == day))
            for mood in parsed.moods:
                stmt = insert(MoodEntry).values(
                    owner_id=owner_id,
                    day=day,
                    taken_at=readers.utc(mood.taken_at),
                    kind=mood.kind,
                    valence=mood.valence,
                    labels=mood.labels,
                    associations=mood.associations,
                )
                await db.execute(stmt.on_conflict_do_nothing())
                stats.mood_entries += 1

    mini = _day_dir(raw / "mac-mini", day)
    manifest = _load_json(mini / "manifest.json")
    if source_ok(manifest, "imessage") and (data := _load_json(mini / "imessage.json")) is not None:
        await _replace_metrics(db, owner_id, day, "imessage", readers.read_imessage(data), stats)
    if opts.ha_person and source_ok(manifest, "home-assistant"):
        if (data := _load_json(mini / "home-assistant.json")) is not None:
            metrics = readers.read_home_assistant(data, opts.ha_person, opts.ha_exclude_places)
            await _replace_metrics(db, owner_id, day, "home_assistant", metrics, stats)
    if source_ok(manifest, "timing") and (data := _load_json(mini / "app-usage.json")) is not None:
        await _replace_metrics(db, owner_id, day, "app_usage", readers.read_app_usage(data), stats)
    if source_ok(manifest, "tasks") and (data := _load_json(mini / "tasks.json")) is not None:
        await _replace_metrics(db, owner_id, day, "tasks", readers.read_tasks(data), stats)
    if source_ok(manifest, "home-tidiness") and (data := _load_json(mini / "home-tidiness.json")) is not None:
        if (rating := readers.read_home_tidiness(data)) is not None:
            await _store_tidiness(db, owner_id, day, rating, stats)

    transcript = raw / "house-transcripts" / f"{day.year:04d}" / f"{day.isoformat()}.md"
    try:
        text = transcript.read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError, PermissionError:
        text = None
    if text is not None:
        await _replace_metrics(db, owner_id, day, "transcripts", readers.read_transcript(text), stats)
        text = None


async def run_import(db: AsyncSession, opts: ImportOptions, today: date) -> tuple[ImportRun, ImportStats]:
    """Import since..until (default: the first Apple Health day..today), then recompute scores
    from the first imported day on. The caller commits."""
    owner = await owner_user(db, opts.owner_email)
    run = ImportRun(owner_id=owner.id)
    db.add(run)
    await db.flush()
    stats = ImportStats()
    start = opts.since or first_health_day(opts.raw) or today
    end = min(opts.until or today, today)
    day = start
    while day <= end:
        await import_day(db, owner.id, day, opts, stats)
        day += timedelta(days=1)
    days = await scores.recompute(db, owner.id, start, today) if start <= today else 0
    run.finished_at = utcnow()
    run.status = "ok"
    run.days_seen = stats.days_seen
    run.metric_rows = stats.metric_rows
    run.stats = {**stats.as_dict(), "scored_days": days, "from": start.isoformat(), "to": end.isoformat()}
    logger.info("import done: %s", json.dumps(run.stats))
    return run, stats
