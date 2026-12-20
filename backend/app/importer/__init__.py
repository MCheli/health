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

from app.importer import derived, readers
from app.models import AIRating, BloodPressureReading, DailyMetric, ImportRun, MoodEntry, User, utcnow
from app.services import scores
from app.services.access import normalize_email

logger = logging.getLogger("health.importer")

# The chore tracker's daily camera pass rates each room; the mean of the messier half of the rooms is
# the Home AI rating. Its open camera chores are a daily metric (chores_open, chores_oldest_days).
TIDINESS_COMPONENT = "home"
TIDINESS_SOURCE = "chore-tracker"  # stored as the rating's model, shown as its source
CHORES_SOURCE = "chore_tracker"  # daily_metrics source of the open chore counts


@dataclass
class ImportOptions:
    raw: Path
    owner_email: str
    since: date | None = None  # first day to import (None: the first Apple Health day)
    until: date | None = None
    ha_person: str | None = None  # Home Assistant person entity; no presence data without it
    ha_exclude_places: tuple[str, ...] = ("work",)
    # Zones that overlap home (e.g. next door): time there counts as home while indoor motion goes on.
    ha_near_home_places: tuple[str, ...] = ()
    # Substrings of the bedroom/bathroom sensors' entity ids (the night's quiet zone).
    ha_bed_area: tuple[str, ...] = ("master_bedroom", "bedroom_motion", "master_bathroom")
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
    near_home_zones: int = 0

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
            "near_home_zones": self.near_home_zones,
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
    """Upsert the day's Home rating from the chore tracker. Evidence is room counts only."""
    stmt = insert(AIRating).values(
        owner_id=owner_id,
        day=day,
        component=TIDINESS_COMPONENT,
        value=round(rating.value, 1),
        evidence=f"{rating.rooms} room{'s' if rating.rooms != 1 else ''} rated; mean of the messier {rating.counted}",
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
    prev_mini = _day_dir(raw / "mac-mini", day - timedelta(days=1))
    manifest = _load_json(mini / "manifest.json")
    prev_manifest = _load_json(prev_mini / "manifest.json")
    if source_ok(manifest, "imessage") and (data := _load_json(mini / "imessage.json")) is not None:
        await _replace_metrics(db, owner_id, day, "imessage", readers.read_imessage(data), stats)
    usage = _timing(manifest, mini)
    # Timing's "empty" can't tell a day without a Mac from a day it didn't sync (Oct 2-25, 2026:
    # 20 of 24 days empty, office days included), so an empty day is unknown, not 0 minutes.
    await _replace_metrics(db, owner_id, day, "app_usage", readers.read_app_usage(usage) if usage else {}, stats)
    if source_ok(manifest, "tasks") and (data := _load_json(mini / "tasks.json")) is not None:
        await _replace_metrics(db, owner_id, day, "tasks", readers.read_tasks(data), stats)
    tidy = _load_json(mini / "home-tidiness.json") if source_ok(manifest, "home-tidiness") else None
    if tidy is not None and (rating := readers.read_home_tidiness(tidy)) is not None:
        await _store_tidiness(db, owner_id, day, rating, stats)
    await _replace_metrics(
        db, owner_id, day, CHORES_SOURCE, readers.read_chore_backlog(tidy) if tidy is not None else {}, stats
    )

    ha = prev_ha = None
    if opts.ha_person and source_ok(manifest, "home-assistant"):
        ha = _load_json(mini / "home-assistant.json")
    if opts.ha_person and source_ok(prev_manifest, "home-assistant"):
        prev_ha = _load_json(prev_mini / "home-assistant.json")
    derived_metrics = _derived(day, opts, health, ha, prev_ha, manifest, prev_manifest, mini, prev_mini)
    if ha is not None:
        metrics = readers.read_home_assistant(
            ha, opts.ha_person, opts.ha_exclude_places, opts.ha_near_home_places, opts.ha_bed_area
        )
        await _replace_metrics(db, owner_id, day, "home_assistant", metrics, stats)
    await _replace_metrics(db, owner_id, day, "derived", derived_metrics, stats)

    transcript = raw / "house-transcripts" / f"{day.year:04d}" / f"{day.isoformat()}.md"
    try:
        text = transcript.read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError, PermissionError:
        text = None
    if text is not None:
        await _replace_metrics(db, owner_id, day, "transcripts", readers.read_transcript(text), stats)
        text = None


def _timing(manifest: dict | None, mini: Path) -> dict | None:
    """The day's Timing data when it is real: collected "ok" (or, on old days without a manifest
    entry, a file with time in it)."""
    status = (((manifest or {}).get("sources") or {}).get("timing") or {}).get("status")
    if status not in (None, "ok"):
        return None
    data = _load_json(mini / "app-usage.json")
    if data is None or (status is None and not data.get("total_active_seconds")):
        return None
    return data


def _derived(
    day: date,
    opts: ImportOptions,
    health: dict | None,
    ha: dict | None,
    prev_ha: dict | None,
    manifest: dict | None,
    prev_manifest: dict | None,
    mini: Path,
    prev_mini: Path,
) -> dict[str, float]:
    """Metrics that combine sources: Apple sleep for the night ending today, time outside, and the
    night in bed / wake time from the house. Numbers only."""
    out: dict[str, float] = {}
    prev_health = _load_json(_day_dir(opts.raw / "iphone-health", day - timedelta(days=1)) / "health.json")
    if (hours := readers.apple_sleep_night(prev_health, health)) is not None:
        out["sleep_hours"] = hours
    parsed = readers.read_health(day, health, ZoneInfo(opts.timezone)).metrics if health is not None else {}
    spans = (
        derived.presence_spans(ha, opts.ha_person, opts.ha_near_home_places, opts.ha_bed_area)
        if ha is not None and opts.ha_person
        else None
    )
    out.update(derived.time_outside(health, parsed.get("daylight_min"), spans, ha, opts.ha_bed_area))
    if opts.ha_person and ha is not None and prev_ha is not None:
        sent_prev = sent_day = ()
        if source_ok(prev_manifest, "imessage") and (m := _load_json(prev_mini / "imessage.json")) is not None:
            sent_prev = readers.sent_times(m)
        if source_ok(manifest, "imessage") and (m := _load_json(mini / "imessage.json")) is not None:
            sent_day = readers.sent_times(m)
        prev_usage, usage = _timing(prev_manifest, prev_mini), _timing(manifest, mini)
        n = derived.night(
            prev_ha,
            ha,
            opts.ha_person,
            opts.ha_near_home_places,
            opts.ha_bed_area,
            sent_prev,
            sent_day,
            (prev_usage or {}).get("last_activity"),
            (usage or {}).get("first_activity"),
        )
        out.update(n.metrics())
    # Wake time: the house's when it has one, else Apple's first steps after 04:00 (days before the
    # house data, nights the house can't read).
    if "wake_min" not in out and "first_movement_min" in parsed:
        out["wake_min"] = parsed["first_movement_min"]
    return out


def detect_near_home(opts: ImportOptions, start: date, end: date) -> set[str]:
    """Near-home zones from the Home Assistant days start..end (see derived.near_home_zones)."""
    files = []
    day = start
    while day <= end:
        if (data := _load_json(_day_dir(opts.raw / "mac-mini", day) / "home-assistant.json")) is not None:
            files.append(data)
        day += timedelta(days=1)
    return derived.near_home_zones(files, opts.ha_person or "")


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
    if opts.ha_person and not opts.ha_near_home_places:
        opts.ha_near_home_places = tuple(sorted(detect_near_home(opts, start - timedelta(days=30), end)))
        stats.near_home_zones = len(opts.ha_near_home_places)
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
