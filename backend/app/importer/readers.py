"""Read one day of raw dumps into counts and numbers. Pure functions over parsed JSON / text.

Privacy rule for everything here: return numbers only. Message text, contact and group names,
transcript text and place names are read in memory to count and are never returned.

Raw layout (see the dump READMEs): <raw>/iphone-health/YYYY/YYYY-MM-DD/health.json,
<raw>/mac-mini/YYYY/YYYY-MM-DD/{imessage,home-assistant,app-usage,tasks,home-tidiness}.json and
<raw>/house-transcripts/YYYY/YYYY-MM-DD.md.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time
from typing import Any
from zoneinfo import ZoneInfo

from app.importer import derived

# Daily totals that are 0, not missing, on a day the Watch was worn (see read_health).
ZERO_WHEN_WORN = ("daylight_min", "exercise_min", "flights", "stand_hours")
FIRST_MOVEMENT_FROM = 4 * 60
STRENGTH = re.compile(r"strength|weight|core_training|resistance", re.I)
TRANSCRIPT_LINE = re.compile(r"^(\d\d):(\d\d):\d\d\s")
LATE_HOURS = {"23", "00", "01", "02", "03"}


@dataclass
class BPReading:
    taken_at: datetime
    systolic: int
    diastolic: int
    pulse: int | None
    device: str | None


@dataclass
class Mood:
    taken_at: datetime
    kind: str
    valence: float
    labels: list[str]
    associations: list[str]


@dataclass
class TidinessRating:
    value: float  # mean of the messier half of the room ratings, 0-100
    rooms: int  # rooms rated
    counted: int  # rooms in the messier half
    rubric_version: str


@dataclass
class HealthDay:
    metrics: dict[str, float] = field(default_factory=dict)
    bp: list[BPReading] = field(default_factory=list)
    moods: list[Mood] = field(default_factory=list)


def _num(v: Any) -> float | None:
    """A plain number, or the avg of a {avg, min, max, n} summary."""
    if isinstance(v, bool):
        return None
    if isinstance(v, int | float):
        return float(v)
    if isinstance(v, Mapping):
        for key in ("avg", "value", "qty"):
            if isinstance(v.get(key), int | float) and not isinstance(v.get(key), bool):
                return float(v[key])
    return None


def _minutes(hhmm: Any) -> float | None:
    if not isinstance(hhmm, str):
        return None
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", hhmm.strip())
    return int(m[1]) * 60 + int(m[2]) if m else None


def _local_dt(day: date, value: Any, tz: ZoneInfo) -> datetime | None:
    """HH:MM on `day`, an ISO timestamp, or None."""
    if not isinstance(value, str) or not value:
        return None
    mins = _minutes(value)
    if mins is not None:
        return datetime.combine(day, time(int(mins // 60), int(mins % 60)), tz)
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=tz)


SIMPLE = {
    "steps": "steps",
    "walking_running_km": "distance_km",
    "flights_climbed": "flights",
    "active_energy_kcal": "active_kcal",
    "exercise_minutes": "exercise_min",
    "stand_hours": "stand_hours",
    "time_in_daylight_min": "daylight_min",
    "mindful_minutes": "mindful_min",
    "resting_heart_rate_bpm": "resting_hr",
    "walking_heart_rate_bpm": "walking_hr",
    "hrv_sdnn_ms": "hrv_sdnn",
    "hrv_rmssd_ms": "hrv_rmssd",
    "blood_oxygen_pct": "spo2",
    "respiratory_rate": "respiratory_rate",
    "wrist_temperature_delta_c": "wrist_temp_delta",
}
BODY = {
    "weight_lb": "weight_lb",
    "body_fat_pct": "body_fat_pct",
    "bmi": "bmi",
    "lean_body_mass_lb": "lean_mass_lb",
    "vo2_max": "vo2_max",
    "six_minute_walk_m": "six_minute_walk_m",
}
MOOD_KINDS = {
    "dailymood": "daily_mood",
    "daily_mood": "daily_mood",
    "daily": "daily_mood",
    "momentaryemotion": "momentary_emotion",
    "momentary_emotion": "momentary_emotion",
    "momentary": "momentary_emotion",
}


def _strings(v: Any) -> list[str]:
    if not isinstance(v, list):
        return []
    return [str(x)[:40] for x in v if isinstance(x, str | int)][:20]


def read_state_of_mind(day: date, entries: Any, tz: ZoneInfo) -> list[Mood]:
    """Apple Health State of Mind entries, in whichever of the shapes Health Auto Export may use:
    a list of {time|start|date, valence, kind, labels, associations}. Entries without a valence
    in -1..+1 are skipped."""
    out: list[Mood] = []
    if isinstance(entries, Mapping):
        entries = entries.get("data") or entries.get("entries") or []
    if not isinstance(entries, list):
        return out
    for e in entries:
        if not isinstance(e, Mapping):
            continue
        valence = _num(e.get("valence"))
        if valence is None or not -1.0 <= valence <= 1.0:
            continue
        when = None
        for key in ("time", "start", "date", "startDate"):
            when = _local_dt(day, e.get(key), tz)
            if when:
                break
        if when is None:
            when = datetime.combine(day, time(12, 0), tz)
        kind = MOOD_KINDS.get(str(e.get("kind", "")).replace(" ", "").lower(), "momentary_emotion")
        out.append(Mood(when, kind, valence, _strings(e.get("labels")), _strings(e.get("associations"))))
    return out


def read_health(day: date, data: Mapping, tz: ZoneInfo) -> HealthDay:
    out = HealthDay()
    m = out.metrics
    for key, name in SIMPLE.items():
        v = _num(data.get(key))
        if v is not None:
            m[name] = v
    body = data.get("body")
    if isinstance(body, Mapping):
        for key, name in BODY.items():
            v = _num(body.get(key))
            if v is not None:
                m[name] = v
    movement = data.get("movement")
    if isinstance(movement, Mapping):
        first = _minutes(movement.get("first_steps")) or _minutes(movement.get("first_heart_rate"))
        last = _minutes(movement.get("last_steps")) or _minutes(movement.get("last_heart_rate"))
        # Steps before 04:00 are the night before (coming home, a trip downstairs), not waking up.
        if first is not None and first >= FIRST_MOVEMENT_FROM:
            m["first_movement_min"] = first
        if last is not None:
            m["last_movement_min"] = last
        if isinstance(movement.get("watch_worn"), bool):
            m["watch_worn"] = 1.0 if movement["watch_worn"] else 0.0
    # Worn all day and nothing recorded is a real zero for these totals (the Watch writes samples
    # only while it happens). Only when the day's steps synced, so a sync gap stays missing.
    if m.get("watch_worn") == 1.0 and "steps" in m:
        for name in ZERO_WHEN_WORN:
            m.setdefault(name, 0.0)
    workouts = data.get("workouts") if isinstance(data.get("workouts"), list) else []
    if data.get("steps") is not None or workouts:
        # A day with Apple Health data and no workouts is a real zero.
        strength = [w for w in workouts if isinstance(w, Mapping) and STRENGTH.search(str(w.get("activity", "")))]
        m["workouts"] = float(len(workouts))
        m["workout_min"] = float(sum(_num(w.get("minutes")) or 0 for w in workouts if isinstance(w, Mapping)))
        m["strength_sessions"] = 1.0 if strength else 0.0
    for r in data.get("blood_pressure") or []:
        if not isinstance(r, Mapping):
            continue
        s, d = _num(r.get("systolic")), _num(r.get("diastolic"))
        when = _local_dt(day, r.get("time"), tz)
        if s is None or d is None or when is None or not (50 <= s <= 260 and 30 <= d <= 160):
            continue
        pulse = _num(r.get("pulse"))
        device = r.get("source") if isinstance(r.get("source"), str) else None
        out.bp.append(
            BPReading(
                when, int(round(s)), int(round(d)), int(pulse) if pulse else None, (device or None) and device[:64]
            )
        )
    for key in ("state_of_mind", "stateOfMind", "mood"):
        if key in data:
            out.moods.extend(read_state_of_mind(day, data[key], tz))
    return out


def _sleep_segments(data: Mapping | None) -> list[tuple[int, int, str]]:
    """A health.json's sleep segments as (start, end, stage), start/end in minutes of the file's own
    clock (HH:MM), in the order the file lists them."""
    out = []
    for night in (data or {}).get("sleep") or []:
        if not isinstance(night, Mapping):
            continue
        for seg in night.get("segments") or []:
            if not isinstance(seg, Mapping):
                continue
            a, b = _minutes(seg.get("start")), _minutes(seg.get("end"))
            if a is not None and b is not None:
                out.append((int(a), int(b), str(seg.get("stage") or "")))
    return out


def _absolute(segs: list[tuple[int, int, str]], day_offset: int) -> list[tuple[int, int, str]]:
    """Place a file's segments on a timeline (minutes from 00:00 of the file's day). Health Auto
    Export files a segment under every day it touches, so a night crossing midnight shows up in both
    days' files with only HH:MM times. When the list wraps past midnight, the part before the wrap is
    either the evening before (the night ends on this day) or this evening (it ends tomorrow): take
    the placement under which more segments touch the file's own day; a tie means the night ends
    on this day."""
    wrap = next((i for i in range(1, len(segs)) if segs[i][0] < segs[i - 1][0] - 360), None)
    if wrap is None and segs and segs[-1][1] < segs[-1][0]:
        wrap = len(segs)  # the last segment itself crosses midnight

    def place(base: int) -> list[tuple[int, int]]:
        out = []
        for i, (a, b, _) in enumerate(segs):
            off = base + (1440 if wrap is not None and i >= wrap else 0)
            out.append((a + off, b + off + (1440 if b < a else 0)))
        return out

    def touching(placed: list[tuple[int, int]]) -> int:
        return sum(1 for a, b in placed if b > 0 and a < 1440)

    base = 0
    if wrap is not None and touching(place(-1440)) >= touching(place(0)):
        base = -1440
    return [(a + day_offset, b + day_offset, st) for (a, b), (_, _, st) in zip(place(base), segs, strict=True)]


def apple_sleep_night(prev: Mapping | None, cur: Mapping | None) -> float | None:
    """Hours asleep (stages other than awake/in bed) for the sleep that ended on `cur`'s day (from
    18:00 the day before to 18:00), from that day's and the day before's health.json. Each segment
    counts once even though both files carry it."""
    p, c = _sleep_segments(prev), _sleep_segments(cur)
    if not c and not p:
        return None
    placed = set(_absolute(p, -1440)) | set(_absolute(c, 0))
    asleep = sorted({(a, b) for a, b, st in placed if st not in ("awake", "inBed", "in_bed") and -360 < b <= 1080})
    total, cursor = 0, None
    for a, b in asleep:  # union of intervals
        if cursor is not None and a < cursor:
            a = cursor
        if b > a:
            total += b - a
        cursor = max(cursor or b, b)
    return round(total / 60, 2) if total else None


def sent_times(data: Mapping) -> list[str]:
    """HH:MM:SS of the messages the owner sent that day. Times only."""
    out = []
    for msg in data.get("messages") or []:
        if isinstance(msg, Mapping) and (msg.get("from_me") is True or msg.get("sender") == "me"):
            t = msg.get("time")
            if isinstance(t, str):
                out.append(t)
    return sorted(out)


def read_imessage(data: Mapping) -> dict[str, float]:
    """Counts only: distinct people, two-way conversations, share of messages sent."""
    convs = [c for c in data.get("conversations") or [] if isinstance(c, Mapping)]
    people: set[str] = set()
    two_way = direct = group = 0
    sent = total = 0
    for c in convs:
        n = int(_num(c.get("messages")) or 0)
        mine = int(_num(c.get("from_me")) or 0)
        total += n
        sent += mine
        if mine > 0 and n - mine > 0:
            two_way += 1
        if c.get("kind") == "group":
            group += 1
        else:
            direct += 1
        for p in c.get("participants") or []:
            if isinstance(p, str) and p.strip() and p.strip().lower() != "me":
                people.add(p.strip().lower())
    out = {
        "msg_messages": float(total),
        "msg_people": float(len(people)),
        "msg_two_way": float(two_way),
        "msg_direct_conversations": float(direct),
        "msg_group_conversations": float(group),
    }
    if total:
        out["msg_sent_share"] = sent / total
    people.clear()
    return out


def read_home_assistant(
    data: Mapping,
    person: str,
    exclude_places: Iterable[str],
    near_home: Iterable[str] = (),
    bed_area: Sequence[str] = (),
) -> dict[str, float]:
    """Hours away from home, on outings (away, not at work) and at named places (friends',
    family's), for one person entity, with near-home zone jitter folded into home
    (derived.presence_spans). Place names are matched, never returned."""
    spans = derived.presence_spans(data, person, near_home, bed_area)
    return derived.presence_metrics(spans, exclude_places)


def read_app_usage(data: Mapping) -> dict[str, float]:
    out: dict[str, float] = {}
    if isinstance(data.get("total_active_seconds"), int | float):
        out["screen_min"] = float(data["total_active_seconds"]) / 60
    late = 0.0
    for h in data.get("by_hour") or []:
        if isinstance(h, Mapping) and str(h.get("hour")) in LATE_HOURS:
            late += float(_num(h.get("seconds")) or 0)
    if out:
        out["late_screen_min"] = late / 60
    return out


def read_tasks(data: Mapping) -> dict[str, float]:
    counts = data.get("counts") or {}
    out = {}
    for key in ("created", "completed", "canceled", "pushed"):
        v = _num(counts.get(key))
        if v is not None:
            out[f"tasks_{key}"] = v
    open_ = data.get("open_at_end_of_day") or {}
    if isinstance(open_.get("personal"), int | float):
        out["tasks_open_personal"] = float(open_["personal"])
    return out


def messier_half(ratings: Iterable[float]) -> list[float]:
    """The lower half of the ratings, rounded up (4 rooms -> the two lowest, 3 -> two, 1 -> one), so a
    tidy room can't offset a messy one."""
    ordered = sorted(ratings)
    return ordered[: (len(ordered) + 1) // 2]


def read_home_tidiness(data: Mapping) -> TidinessRating | None:
    """The chore tracker's room ratings (mac-mini `home-tidiness.json`): the house's tidiness is the
    mean of the messier half of the valid room ratings (0-100), with how many rooms were rated. Room
    names and reasons are not returned."""
    ratings = []
    for r in data.get("rooms") or []:
        if not isinstance(r, Mapping):
            continue
        v = _num(r.get("rating"))
        if v is not None and 0.0 <= v <= 100.0:
            ratings.append(v)
    if not ratings:
        return None
    version = data.get("rubric_version")
    worst = messier_half(ratings)
    return TidinessRating(sum(worst) / len(worst), len(ratings), len(worst), str(version)[:32] if version else "")


def read_chore_backlog(data: Mapping) -> dict[str, float]:
    """From the same file (rubric home-v2 on), the chore backlog when the rating was taken: open
    chore-tracker chores (`chores_open`), the oldest one's age in days (`chores_oldest_days`) and the
    days all of them have been waiting in total (`chores_waiting_days`). Missing = unknown."""
    out = {}
    for key, metric in (
        ("open_chores", "chores_open"),
        ("oldest_open_chore_days", "chores_oldest_days"),
        ("chore_days_waiting", "chores_waiting_days"),
    ):
        v = _num(data.get(key))
        if v is not None and 0 <= v <= 10_000:
            out[metric] = v
    return out


def read_transcript(text: str) -> dict[str, float]:
    """Lines of speech and minutes with speech. The text itself is discarded."""
    lines = 0
    minutes: set[str] = set()
    for line in text.splitlines():
        m = TRANSCRIPT_LINE.match(line)
        if m:
            lines += 1
            minutes.add(m[1] + m[2])
    return {"speech_lines": float(lines), "speech_minutes": float(len(minutes))}


def utc(dt: datetime) -> datetime:
    return dt.astimezone(UTC)
