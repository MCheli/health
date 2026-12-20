"""Signals derived from several raw sources at once: presence with near-home jitter resolved, time
outside, and the night's sleep window from the house. Pure functions over parsed JSON; numbers only
(no place, room or person names leave this module).

Times are minutes from 00:00 of the day being imported (the "wake day" for a night); the evening
before is negative (-360 = 18:00 the day before).

Evidence behind the rules (owner's data, Oct-Dec 2026; counts only):
- When the owner is away (`not_home` or a work zone), indoor motion is 0-2 events per span; during
  multi-hour spans in a zone next door it is 14-286 events. So a near-home zone span with indoor
  motion is the phone's location jitter, not a visit.
- The house can't see the bedroom from the inside reliably, but it sees the last activity outside
  the bedroom and bathroom at night and the first in the morning. The wake time this gives is within
  a median 14 minutes of the first steps in Apple Health (60 nights).
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

DAY = 1440
NOT_A_PLACE = {"home", "not_home", "unavailable", "unknown", ""}
# Indoor occupancy/motion sensors: binary sensors whose id says motion, occupancy or presence.
INDOOR_SENSOR = re.compile(r"motion|occupancy|presence", re.I)
# Never indoor: door cameras, driveway, yard, vehicles, whole-house aggregates and appliances.
NOT_INDOOR = re.compile(
    r"front_door|doorbell|driveway|porch|yard|garden|outdoor|outside|garage|vehicle|animal|person_detected|"
    r"climate|window|battery|problem|opening|refrigerator|washer|dryer|printer|x1c",
    re.I,
)
# Walking cadence: about 100 steps a minute is ordinary walking (Tudor-Locke et al., Br J Sports Med 2018).
STEPS_PER_MIN = 100.0
OUTDOOR_WORKOUT = re.compile(r"walk|hik|run|cycl|golf|ski|snowshoe|paddl|row|swim_open|yard|garden", re.I)


def _secs(hms: Any) -> int | None:
    if not isinstance(hms, str):
        return None
    m = re.fullmatch(r"(\d{1,2}):(\d{2})(?::(\d{2}))?", hms.strip())
    if not m:
        return None
    return int(m[1]) * 3600 + int(m[2]) * 60 + int(m[3] or 0)


def _span_bounds(s: Mapping) -> tuple[int, int] | None:
    """(start, end) seconds of a collector span; an end of 00:00:00 is midnight at the day's end
    (a whole day is written 00:00:00 to 00:00:00)."""
    a, b = _secs(s.get("from")), _secs(s.get("to"))
    if a is None or b is None:
        return None
    if b == 0 or b < a:
        b = 86400
    return a, b


# --------------------------------------------------------------------------------- indoor motion


@dataclass
class Motion:
    minute: int  # start, minutes from 00:00 of the day the file is for (plus an offset)
    sensor: str  # a stable index, never the entity's name
    bed_area: bool


def indoor_motion(ha: Mapping, bed_area: Sequence[str], offset: int = 0) -> list[Motion]:
    """Starts of indoor motion/occupancy "on" spans. Spans that merely continue over midnight (start
    00:00:00) are not starts. Two entities of one physical sensor (identical start minutes) count once."""
    by_entity: dict[str, set[int]] = {}
    for eid, rec in (ha.get("rooms") or {}).items():
        if not isinstance(rec, Mapping) or not INDOOR_SENSOR.search(eid) or NOT_INDOOR.search(eid):
            continue
        starts = set()
        for s in rec.get("spans") or []:
            if not isinstance(s, Mapping) or s.get("state") != "on" or s.get("from") == "00:00:00":
                continue
            a = _secs(s.get("from"))
            if a is not None:
                starts.add(a // 60)
        if starts:
            by_entity[eid] = starts
    # Fold duplicates: an entity whose starts are (nearly) the same set as an earlier one's.
    kept: list[tuple[str, set[int]]] = []
    for eid, starts in sorted(by_entity.items()):
        if any(len(starts & k) >= 0.8 * max(len(starts), len(k)) for _, k in kept):
            continue
        kept.append((eid, starts))
    bed = [b.lower() for b in bed_area if b.strip()]
    out = []
    for i, (eid, starts) in enumerate(kept):
        is_bed = any(b in eid.lower() for b in bed)
        out.extend(Motion(m + offset, str(i), is_bed) for m in starts)
    out.sort(key=lambda m: m.minute)
    return out


# --------------------------------------------------------------------------------- presence


def presence_spans(
    ha: Mapping, person: str, near_home: Iterable[str], bed_area: Sequence[str] = ()
) -> list[tuple[int, int, str]]:
    """The person's spans (seconds, state) with near-home jitter folded into "home".

    A span in a near-home zone (a zone that overlaps home, e.g. next door) counts as home when
    indoor motion keeps firing during it (at least 2 starts and 1 per hour), when it is under
    5 minutes (passing through on the way out), or when it starts overnight (22:00-07:00): asleep
    at home, the phone drifts while it lies still (an overnight stay next door would look the same
    to the house, so it can't be told apart)."""
    p = (ha.get("presence") or {}).get(person)
    if not isinstance(p, Mapping):
        return []
    near = {n.strip().lower() for n in near_home if n.strip()}
    motion = indoor_motion(ha, bed_area) if near else []
    out = []
    for s in p.get("spans") or []:
        if not isinstance(s, Mapping):
            continue
        bounds = _span_bounds(s)
        if bounds is None:
            continue
        a, b = bounds
        state = str(s.get("state", ""))
        if state.lower() in near:
            n = sum(1 for m in motion if a <= m.minute * 60 < b)
            hours = (b - a) / 3600
            overnight = a >= 22 * 3600 or a < 7 * 3600
            if b - a <= 300 or (n >= 2 and n >= hours) or overnight:
                state = "home"
        out.append((a, b, state))
    return out


def presence_metrics(spans: Sequence[tuple[int, int, str]], exclude_places: Iterable[str]) -> dict[str, float]:
    """away_hours (all time not home), outing_hours (away, not at a work place), named_place_hours
    (at named zones that aren't work), presence_hours (time covered)."""
    known = [(a, b, s) for a, b, s in spans if s not in ("unavailable", "unknown")]
    if not known:
        return {}
    excluded = {p.strip().lower() for p in exclude_places}
    away = sum(b - a for a, b, s in known if s != "home")
    outing = sum(b - a for a, b, s in known if s != "home" and s.lower() not in excluded)
    places = sum(b - a for a, b, s in known if s.lower() not in NOT_A_PLACE and s.lower() not in excluded)
    return {
        "away_hours": away / 3600,
        "outing_hours": outing / 3600,
        "named_place_hours": places / 3600,
        "presence_hours": sum(b - a for a, b, _ in known) / 3600,
    }


def _seconds_by_hour(spans: Sequence[tuple[int, int, str]]) -> list[dict[str, int]]:
    hours: list[dict[str, int]] = [{} for _ in range(24)]
    for a, b, s in spans:
        for h in range(a // 3600, min(23, (b - 1) // 3600) + 1):
            lo, hi = max(a, h * 3600), min(b, (h + 1) * 3600)
            if hi > lo:
                hours[h][s] = hours[h].get(s, 0) + hi - lo
    return hours


# --------------------------------------------------------------------------------- time outside


def time_outside(
    health: Mapping | None,
    daylight_min: float | None,
    spans: Sequence[tuple[int, int, str]] | None,
    ha: Mapping | None,
    bed_area: Sequence[str] = (),
) -> dict[str, float]:
    """Minutes outside, as the largest of several lower bounds (each source sees a different part):

    - outside_daylight_min: the Watch's time in daylight (0 when worn and nothing recorded).
    - outside_workout_min: outdoor workouts (a GPS route or an outdoor kind).
    - outside_walk_min: walking while away and not at a named place or work (`not_home`): steps in
      the away part of each hour at 100 steps a minute, at most the minutes away.
    - outside_home_min: whole hours at home with 400+ steps and at most one indoor motion start per
      100 steps (moving about while the indoor sensors stay quiet: the yard, the driveway).

    outside_min = max(daylight, workouts, walking away + outside at home). Missing when there is no
    Apple Health day at all."""
    if health is None:
        return {}
    out: dict[str, float] = {}
    workouts = [w for w in health.get("workouts") or [] if isinstance(w, Mapping)]
    route_min = 0.0
    for w in workouts:
        loc = str(w.get("location") or "").lower()
        if w.get("route") or loc == "outdoor" or (loc != "indoor" and OUTDOOR_WORKOUT.search(str(w.get("activity")))):
            route_min += float(w.get("minutes") or 0)
    out["outside_workout_min"] = route_min
    if daylight_min is not None:
        out["outside_daylight_min"] = float(daylight_min)
    walk = home = None
    if spans and ha is not None:
        steps = ((health.get("by_hour") or {}).get("steps")) or {}
        hours = _seconds_by_hour(spans)
        motion = indoor_motion(ha, bed_area)
        per_hour = [0] * 24
        for m in motion:
            if 0 <= m.minute < DAY:
                per_hour[m.minute // 60] += 1
        walk = home = 0.0
        for h in range(24):
            st = float(steps.get(f"{h:02d}", 0) or 0)
            if not st:
                continue
            total = sum(hours[h].values()) or 3600
            away_s = hours[h].get("not_home", 0)
            if away_s:
                walk += min(st * away_s / total / STEPS_PER_MIN, away_s / 60)
            if hours[h].get("home", 0) >= 3000 and st >= 400 and st / (per_hour[h] + 1) >= STEPS_PER_MIN:
                home += min(st / STEPS_PER_MIN, 60.0)
        out["outside_walk_min"] = round(walk, 1)
        out["outside_home_min"] = round(home, 1)
    candidates = [route_min] + ([daylight_min] if daylight_min is not None else [])
    if walk is not None:
        candidates.append(walk + home)
    if daylight_min is None and walk is None and not route_min:
        return out  # nothing that could see outdoor time (no Watch, no house data)
    out["outside_min"] = round(max(candidates), 1)
    return out


# --------------------------------------------------------------------------------- the night


@dataclass
class Night:
    bed: int | None  # minutes from 00:00 of the wake day (negative: the evening before)
    wake: int | None
    reason: str = "ok"

    def metrics(self) -> dict[str, float]:
        out: dict[str, float] = {}
        if self.wake is not None:
            out["wake_min"] = float(self.wake)
        if self.bed is not None:
            out["bedtime_min"] = float(self.bed + 720)  # minutes after noon the day before
        if self.bed is not None and self.wake is not None:
            out["in_bed_hours"] = round((self.wake - self.bed) / 60, 2)
        return out


def _light_off_times(ha: Mapping, bed_area: Sequence[str], offset: int) -> list[int]:
    """Ends of bed-area light "on" / media "playing" spans (lights out, screen off)."""
    bed = [b.lower() for b in bed_area if b.strip()]
    out = []
    for section in ("rooms", "devices"):
        for eid, rec in (ha.get(section) or {}).items():
            if not eid.startswith(("light.", "media_player.")) or not any(b in eid.lower() for b in bed):
                continue
            for s in rec.get("spans") or [] if isinstance(rec, Mapping) else []:
                if isinstance(s, Mapping) and s.get("state") in ("on", "playing") and (bd := _span_bounds(s)):
                    if bd[1] < 86400:
                        out.append(bd[1] // 60 + offset)
    return out


def _coverage_end(ha: Mapping, person: str) -> int:
    p = (ha.get("presence") or {}).get(person) or {}
    ends = [bd[1] for s in p.get("spans") or [] if isinstance(s, Mapping) and (bd := _span_bounds(s))]
    return max(ends) // 60 if ends else 0


def night(
    ha_prev: Mapping | None,
    ha_day: Mapping | None,
    person: str,
    near_home: Iterable[str],
    bed_area: Sequence[str],
    sent_prev: Sequence[str] = (),
    sent_day: Sequence[str] = (),
    mac_last_prev: str | None = None,
    mac_first_day: str | None = None,
    isolated_min: int = 15,
    chain_min: int = 20,
) -> Night:
    """The night ending on the wake day: in bed from the last activity outside the bedroom/bathroom
    (plus the bedtime routine there) to the first activity in the morning (minus the morning routine
    there). Activity = indoor motion outside the bed area (isolated single-sensor blips, e.g. a pet,
    don't count), messages sent, the Macs' first/last activity. Unknown when away for the night."""
    if ha_prev is None or ha_day is None:
        return Night(None, None, "no house data")
    near = tuple(near_home)
    spans = presence_spans(ha_day, person, near, bed_area)
    if not spans:
        return Night(None, None, "no presence")
    away = sum(min(b, 5 * 3600) - max(a, 3600) for a, b, s in spans if s != "home" and b > 3600 and a < 5 * 3600)
    if away > 1800:
        return Night(None, None, "away")
    motion = indoor_motion(ha_prev, bed_area, -DAY) + indoor_motion(ha_day, bed_area, 0)
    motion = [m for m in motion if -360 <= m.minute <= 780]
    awake: list[tuple[int, str]] = [(m.minute, m.sensor) for m in motion if not m.bed_area]
    for t, off in [(x, -DAY) for x in sent_prev] + [(x, 0) for x in sent_day]:
        if (sec := _secs(t)) is not None and -360 <= sec // 60 + off <= 780:
            awake.append((sec // 60 + off, "msg"))
    for t, off in ((mac_last_prev, -DAY), (mac_first_day, 0)):
        if (sec := _secs(t)) is not None and -360 <= sec // 60 + off <= 780:
            awake.append((sec // 60 + off, "mac"))
    awake.sort()

    def isolated(i: int) -> bool:
        t, s = awake[i]
        if s in ("msg", "mac"):
            return False
        return not any(abs(t2 - t) <= isolated_min and s2 != s for j, (t2, s2) in enumerate(awake) if j != i)

    times = [t for i, (t, _) in enumerate(awake) if not isolated(i)]
    if len(times) < 2:
        return Night(None, None, "too little activity")
    best = None
    pts = [-360, *times, 780]
    for a, b in zip(pts, pts[1:], strict=False):
        if a <= 180 and b >= 240 and (best is None or b - a > best[1] - best[0]):
            best = (a, b)
    if best is None:
        return Night(None, None, "no quiet night")
    bed, wake = best
    bed_events = sorted(m.minute for m in motion if m.bed_area)
    t = bed
    for x in (x for x in bed_events if x > bed):
        if x - t <= chain_min and x < bed + 90:
            t = x
        else:
            break
    bed = t
    lights = [x for x in _light_off_times(ha_prev, bed_area, -DAY) + _light_off_times(ha_day, bed_area, 0)]
    lights = [x for x in lights if bed <= x <= 240]
    if lights:
        bed = max(lights)
    t = wake
    for x in sorted((x for x in bed_events if x < wake), reverse=True):
        if t - x <= chain_min and x > wake - 90:
            t = x
        else:
            break
    wake = t
    # The first import of the evening before stops at ~22:46; a bedtime at that edge isn't known yet.
    end_prev = _coverage_end(ha_prev, person)
    if best[0] == -360 or (end_prev < DAY - 10 and best[0] >= end_prev - DAY - 30):
        return Night(None, wake, "evening not complete")
    if wake >= 780:
        return Night(None, None, "no morning activity")
    return Night(bed, wake)


def near_home_zones(days: Iterable[Mapping], person: str, min_days: int = 3) -> set[str]:
    """Zones that overlap home, found from the data: the person passes through them for at most
    3 minutes between home and away (leaving or coming back) on at least `min_days` days. Returned
    only to be matched against later; never stored."""
    count: dict[str, int] = {}
    for ha in days:
        seen = set()
        p = (ha.get("presence") or {}).get(person) if isinstance(ha, Mapping) else None
        spans = [s for s in (p or {}).get("spans") or [] if isinstance(s, Mapping) and _span_bounds(s)]
        for prev, cur, nxt in zip(spans, spans[1:], spans[2:], strict=False):
            a, b = _span_bounds(cur)  # type: ignore[misc]
            state = str(cur.get("state", ""))
            if state.lower() in NOT_A_PLACE or b - a > 180:
                continue
            ends = {str(prev.get("state")), str(nxt.get("state"))}
            if ends == {"home", "not_home"}:
                seen.add(state)
        for z in seen:
            count[z] = count.get(z, 0) + 1
    return {z for z, n in count.items() if n >= min_days}
