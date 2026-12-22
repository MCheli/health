"""What moved a score lately, in points of that score, and why.

The number the pages lead with is the 7-day average of the daily score, so "recently" compares
that average with the one a week earlier: the last 7 scored days against the 7 before them.
Pure functions over the stored score details (engine.ScoreResult.as_dict), no database.

How the points are worked out. A daily score is a weighted sum, so each input adds exactly
    share * value,   value = c * score + (1 - c) * floor   (engine.faded)
where share = component weight / all weights * input weight / the component's weights. Every day is
paired with the same weekday a week earlier and an input's change splits, without a remainder, into
    reading:  share * mean(c) * (score now - score then)            the measurement moved
    data:     share * (mean(score) - floor) * (c now - c then)      the data got fresher, older,
                                                                    appeared or went missing
Averaged over the 7 pairs and summed over the inputs this is the change of the 7-day average.
Only "reading" is about the person. The rest is tagged so nobody takes it for a change in health:
"data", "source" (a part went from an estimate to a rating or back), "adjustment" (the nightly
review's) and "scoring" (a new scoring setup; see app.services.scores.recent_movers).
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

WINDOW_DAYS = 7
# Items smaller than this are summed up as "smaller changes"; at most MAX_ITEMS are named.
MIN_POINTS = 0.25
MAX_ITEMS = 4
# Below this freshness an old reading counts for practically nothing.
GONE = 0.05
# A capped component (config "formula_cap") is worth less than its inputs add up to.
ROUNDING = 0.05


@dataclass
class ScoredDay:
    day: date
    score: Mapping[str, Any]  # one score of the stored detail: base, adjustment, value, components
    value: float  # the stored daily score


@dataclass
class _Effect:
    kind: str
    component: Mapping[str, Any]
    key: str  # input key, "" for the whole component
    points: float = 0.0
    fresher: float = 0.0  # data effects: mean change of c


# ---------------------------------------------------------------------------------------------
# Words. Input key -> (short name, sentence start, unit, digits).

READINGS: dict[str, tuple[str, str, str, int]] = {
    "body_fat": ("Body fat", "Reading", "%", 1),
    "weight_vs_target": ("Weight", "Reading", " lb", 1),
    "vo2_max": ("VO2 max", "Reading", "", 1),
    "resting_hr": ("Resting heart rate", "Averaging", " bpm", 0),
    "walking_hr": ("Walking heart rate", "Averaging", " bpm", 0),
    "blood_pressure": ("Blood pressure", "Averaging", "", 0),
    "spo2": ("Blood oxygen", "Averaging", "%", 1),
    "hrv": ("Heart rate variability", "Averaging", " ms", 0),
    "sleep": ("Night in bed", "Averaging", " hours", 1),
    "exercise_minutes": ("Exercise", "Adding up to", " minutes a week", 0),
    "strength_sessions": ("Strength sessions", "Adding up to", " a week", 0),
    "steps": ("Steps", "Averaging", " a day", 0),
    "message_people": ("People messaged", "Averaging", " a day", 1),
    "two_way": ("Two-way conversations", "Averaging", " a day", 1),
    "places": ("Time at friends’ and family’s places", "Adding up to", " hours a week", 1),
    "time_outside": ("Time outside", "Averaging", " minutes a day", 0),
    "outings": ("Hours out, not at work", "Averaging", " a day", 1),
    "steps_outdoors": ("Steps", "Averaging", " a day", 0),
    "open_chores": ("Open camera chores", "At", " open", 0),
    "chore_days": ("Chore backlog", "Open chores have waited", " days in total", 0),
    "wake_regularity": ("Regular wake time", "Wake times varied by about", " minutes", 0),
    "bedtime_regularity": ("Regular bedtime", "Bedtimes varied by about", " minutes", 0),
    "sleep_rhythm": ("Night in bed", "Averaging", " hours", 1),
    "late_screen": ("Late-night screen time", "Averaging", " minutes", 0),
}
# Inputs whose own unit says little: described by their 0-100 score instead.
SCORED: dict[str, tuple[str, str]] = {
    "mood": ("Mood entries", "Averaging"),
    "who5": ("WHO-5 check-in", "The latest answer scored"),
    "tidiness": ("Room tidiness", "The messier rooms were rated"),
    "ai_connection": ("Connection", "The nightly review rated it"),
    "ai_engagement": ("Engagement and tone", "The nightly review rated it"),
}


# Readings where a lower number scores better. (Night in bed can be too short or too long.)
LOWER_IS_BETTER = {
    "body_fat",
    "weight_vs_target",
    "resting_hr",
    "walking_hr",
    "open_chores",
    "chore_days",
    "wake_regularity",
    "bedtime_regularity",
    "late_screen",
}
EITHER_WAY = {"sleep", "sleep_rhythm"}


def _num(v: float, digits: int) -> str:
    if abs(v) < 1e-9:
        return "0"
    text = f"{v:,.{digits}f}"
    return text[1:] if text.startswith("-") and not text.strip("-0.,") else text


def _signed(v: float) -> str:
    text = _num(abs(v), 1)
    return text if text in ("0", "0.0") else f"{'+' if v > 0 else '−'}{text}"


def _pair(now: float, then: float, digits: int) -> tuple[str, str]:
    """Both numbers, with more digits (up to two) when rounding would make them look equal."""
    for d in range(digits, digits + 3):
        a, b = _num(now, d), _num(then, d)
        if a != b:
            return a, b
    return _num(now, digits), _num(then, digits)


def _short_day(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d:%b} {d.day}"


def _name(i: Mapping[str, Any]) -> str:
    key = i["key"]
    if key in READINGS:
        return READINGS[key][0]
    return SCORED[key][0] if key in SCORED else i["label"]


def _sign(v: float, eps: float = 1e-9) -> int:
    return 0 if abs(v) < eps else (1 if v > 0 else -1)


def _ratio(note: str) -> float | None:
    m = re.match(r"([\d.]+)x baseline", note or "")
    return float(m.group(1)) if m else None


def _target(note: str) -> str | None:
    m = re.match(r"target (\d+)$", note or "")
    return m.group(1) if m else None


def _against_normal(ratio: float) -> str:
    pct = round(abs(ratio - 1) * 100)
    return "right at your own normal" if pct == 0 else f"{pct}% {'above' if ratio > 1 else 'below'} your own normal"


def _short(against: str) -> str:
    """The second mention: "12% below" (but "right at your own normal" stays whole)."""
    return against if against.startswith("right") else against.removesuffix(" your own normal")


def _mean(inputs: Sequence[Mapping], field: str) -> float | None:
    vals = [i[field] for i in inputs if i["score"] is not None]
    return sum(vals) / len(vals) if vals else None


def _whole_week_why(points: float, now_days: Sequence[Mapping], then_days: Sequence[Mapping]) -> str:
    """The two weeks' averages, for when the newest figure doesn't tell the story: it went the
    other way, or hardly moved while the week as a whole did."""
    now = now_days[-1]
    key = now["key"]
    _, lead, unit, digits = READINGS.get(key) or ("", "Averaging", " of 100", 0)
    field = "raw" if key in READINGS else "score"
    newest = f"{_num(now[field], digits)}{unit}"
    vague = f"It scored {'higher' if points > 0 else 'lower'} over the week as a whole. The newest figure is {newest}."
    ratios = [[r for i in days if (r := _ratio(i["note"])) is not None] for days in (now_days, then_days)]
    if all(ratios):
        r_now, r_then = (sum(r) / len(r) for r in ratios)
        a, b = _against_normal(r_now), _against_normal(r_then)
        if a == b or _sign(r_now - r_then) != _sign(points):
            return vague
        return f"Over the whole week it was {a}; the week before it was {_short(b)}. The newest figure is {newest}."
    x, y = _mean(now_days, field), _mean(then_days, field)
    a, b = _pair(x, y, max(digits, 1) if max(x, y) < 10 else digits)
    better = _sign(y - x if key in LOWER_IS_BETTER else x - y)
    if a == b or (key not in EITHER_WAY and better != _sign(points)):
        return vague
    if lead == "Adding up to":
        start, unit = "Over the whole week its 7-day total averaged", unit.removesuffix(" a week")
    elif lead in ("Averaging", "Reading", "At"):
        start = "Over the whole week it averaged"
    else:
        start = f"Over the whole week, {lead[0].lower()}{lead[1:]}"
    why = f"{start} {a}{unit}, {'up' if x > y else 'down'} from {b} the week before."
    last = _num(now[field], digits)
    if last == _num(y, digits) != _num(x, digits):
        return f"{why} It is back at {last} now."
    return why if last == _num(x, digits) else f"{why} The newest figure is {last}."


def _reading_why(points: float, now_days: Sequence[Mapping], then_days: Sequence[Mapping]) -> str:
    """`*_days`: the input on each day of the two weeks. The newest day of each is quoted, since
    those are the figures the other pages show; the weeks' averages where those mislead."""
    higher = "higher" if points > 0 else "lower"
    now, then = (d[-1] if d else None for d in (now_days, then_days))
    if not now or not then or now["score"] is None or then["score"] is None:
        return f"Its readings scored {higher} than the week before."
    key = now["key"]
    if key == "blood_pressure" and now["raw_2"] is not None and then["raw_2"] is not None:
        a, b = (f"{_num(i['raw'], 0)}/{_num(i['raw_2'], 0)}" for i in (now, then))
        if now["note"] != then["note"] and _sign(now["score"] - then["score"]) == _sign(points):
            return f"Averaging {a}, in the published “{now['note']}” range; a week earlier {b} was “{then['note']}”."
        return (
            f"It was in a {higher}-scoring published range for more of the week. Averaging {a} now, {b} a week earlier."
        )
    whole = abs(_mean(now_days, "score") - _mean(then_days, "score"))
    if (now["score"] - then["score"]) * _sign(points) <= max(0.01, whole / 2):
        return _whole_week_why(points, now_days, then_days)
    if key in READINGS:
        _, lead, unit, digits = READINGS[key]
        x, y = now["raw"], then["raw"]
    else:
        lead, unit, digits = SCORED[key][1] if key in SCORED else "Scoring", " of 100", 0
        x, y = now["score"], then["score"]
    r_now, r_then = _ratio(now["note"]), _ratio(then["note"])
    if r_now is not None and r_then is not None and _against_normal(r_now) != _against_normal(r_then):
        was = _short(_against_normal(r_then))
        return f"{lead} {_num(x, digits)}{unit}, {_against_normal(r_now)}; a week earlier it was {was}."
    a, b = _pair(x, y, digits)
    if a == b:
        why = f"{lead} {a}{unit}, about the same as a week earlier."
    else:
        why = f"{lead} {a}{unit}, {'up' if x > y else 'down'} from {b} a week earlier."
    t_now, t_then = _target(now["note"]), _target(then["note"])
    if t_now and t_then and t_now != t_then:
        why += f" The target for the season also went from {t_then} to {t_now}."
    return why


def _data_why(e: _Effect, now: Mapping | None, then: Mapping | None, floor: float) -> str:
    low = f"the low default of {_num(floor, 0)}"
    n_c, t_c = (i["freshness"] if i else 0.0 for i in (now, then))
    n_day, t_day = (i["last_day"] if i else None for i in (now, then))
    if e.fresher > 0:
        if n_c > t_c and n_day and now and now["score"] is not None:
            scoring = f"scoring {_num(now['score'], 0)} of 100"
            if t_day is None:
                why = f"First readings, {scoring}. Before them this counted as {low}."
            elif t_c < GONE:
                why = f"Readings are back, {scoring}. The last one before was on {_short_day(t_day)}, so this counted as {low}."
            else:
                why = (
                    f"A reading on {_short_day(n_day)} replaced an old one from {_short_day(t_day)}, so it counts more."
                )
        else:
            why = "Its readings were more up to date over the week as a whole, so it counts more."
        if e.points < 0:
            why += " It scores under that default, so the score goes down. That isn’t a setback."
        return why
    if n_day and n_c < t_c:
        why = f"No new reading since {_short_day(n_day)}, so it counts less and drifts toward {low}."
    elif n_day is None:
        why = f"No readings any more, so it counts as {low}."
    else:
        why = f"It had longer gaps between readings over the week as a whole, so it drifts toward {low}."
    if e.points > 0:
        why += " It scored under that default, so the score goes up. That isn’t an improvement."
    return why


def _component_why(e: _Effect, now: Mapping, then: Mapping, floor: float) -> str:
    a, b = _num(now["value"], 0), _num(then["value"], 0)
    low = f"the low default of {_num(floor, 0)}"
    src = (then["source"], now["source"])
    if e.kind == "source":
        if src == ("formula", "ai"):
            return f"Now rated by the nightly review ({a} of 100). A week earlier it was estimated from counts ({b})."
        if src == ("ai", "formula"):
            return f"No recent nightly rating, so it’s estimated from counts ({a} of 100). A week earlier it was rated {b}."
        return "It was rated by the nightly review on some days and estimated from counts on others."
    if e.kind == "data":
        if src[0] == "none" and src[1] != "none":
            return f"Ratings are in, at {a} of 100. Before them this part counted as {low}."
        if src[1] == "none" and src[0] != "none":
            return f"No recent data, so this part counts as {low}."
        return f"Its data covered {'more' if e.points > 0 else 'less'} of this week than of the week before."
    if a == b or _sign(now["value"] - then["value"]) != _sign(e.points):
        return f"This part scored {'higher' if e.points > 0 else 'lower'} over the week as a whole."
    return f"This part scores {a} of 100, {'up' if now['value'] > then['value'] else 'down'} from {b} a week earlier."


# ---------------------------------------------------------------------------------------------
# Points


def _by_key(items: Sequence[Mapping[str, Any]]) -> dict[str, Mapping[str, Any]]:
    return {i["key"]: i for i in items}


def _through(days: Sequence[ScoredDay], component: str, key: str) -> list[Mapping[str, Any]]:
    """One input on each of the days."""
    found = (_by_key(_by_key(d.score["components"])[component]["inputs"]).get(key) for d in days)
    return [i for i in found if i is not None]


def _capped(c: Mapping[str, Any]) -> bool:
    w = sum(i["weight"] for i in c["inputs"])
    return bool(w) and abs(sum(i["weight"] * i["value"] for i in c["inputs"]) / w - c["value"]) > ROUNDING


def _effects(now: Sequence[ScoredDay], then: Sequence[ScoredDay], floor: float) -> list[_Effect]:
    acc: dict[tuple[str, str, str], _Effect] = {}
    n = len(now)

    def add(kind: str, component: Mapping, key: str, points: float, fresher: float = 0.0) -> None:
        e = acc.setdefault((component["key"], key, kind), _Effect(kind, component, key))
        e.points += points / n
        e.fresher += fresher / n

    for a, b in zip(now, then, strict=True):
        total = sum(c["weight"] for c in a.score["components"]) or 1.0
        old = _by_key(b.score["components"])
        for c in a.score["components"]:
            o = old[c["key"]]
            share = c["weight"] / total
            new_in, old_in = _by_key(c["inputs"]), _by_key(o["inputs"])
            if set(new_in) != set(old_in):
                kind = "data" if "none" in (c["source"], o["source"]) else "source"
                add(kind, c, "", share * (c["value"] - o["value"]), c["coverage"] - o["coverage"])
                continue
            if _capped(c) or _capped(o):
                add("reading", c, "", share * (c["value"] - o["value"]))
                continue
            weights = sum(i["weight"] for i in c["inputs"]) or 1.0
            for key, i in new_in.items():
                j = old_in[key]
                s = share * i["weight"] / weights
                c1, c0 = i["freshness"], j["freshness"]
                # A side without a score has c = 0: the other side's score stands in, so the whole
                # move counts as data appearing or going missing.
                s1 = i["score"] if i["score"] is not None else j["score"]
                s0 = j["score"] if j["score"] is not None else i["score"]
                if s1 is None or s0 is None:
                    continue
                add("reading", c, key, s * (c1 + c0) / 2 * (s1 - s0))
                add("data", c, key, s * ((s1 + s0) / 2 - floor) * (c1 - c0), c1 - c0)
        shift = a.score["adjustment"] - b.score["adjustment"]
        if shift:
            add("adjustment", {"key": "", "label": "Nightly review’s adjustment"}, "", shift)
    return list(acc.values())


def _tenths(values: Sequence[float], total: int) -> list[int]:
    """Each value in tenths of a point, rounded so that together they are exactly `total`
    (largest remainder), like the rounded averages the page shows."""
    out = [math.floor(v * 10) for v in values]
    order = sorted(range(len(values)), key=lambda k: values[k] * 10 - out[k], reverse=True)
    missing = total - sum(out)
    for k in range(abs(missing)):
        if order:
            out[order[k % len(order)] if missing > 0 else order[-1 - k % len(order)]] += 1 if missing > 0 else -1
    return out


def _split(items: list[dict]) -> tuple[list[dict], list[dict]]:
    """The named items (largest first) and the ones summed up as smaller changes."""
    items = sorted(items, key=lambda i: abs(i["points"]), reverse=True)
    named = [i for i in items if abs(i["points"]) >= MIN_POINTS][:MAX_ITEMS] or items[:1]
    rest = items[len(named) :]
    # "1 smaller change" would hide a name for nothing.
    return (named + rest, []) if len(rest) == 1 else (named, rest)


def explain_change(
    days: Sequence[ScoredDay],
    floor: float,
    *,
    extra: Sequence[dict[str, Any]] = (),
    hide: Callable[[str], bool] = lambda key: False,
) -> dict[str, Any]:
    """The recent increases and decreases of one score.

    `days` are the latest 14 scored days in order, details from one scoring setup. `extra` are
    ready-made items ({label, points, why, kind}) for moves outside those details. `hide(input
    key)` is true for inputs this viewer may not see: their moves are reported for the part as a
    whole. Points are rounded to 0.1 so that the items add up to `change`, which is `now` - `before`.
    """
    then, now = days[-2 * WINDOW_DAYS : -WINDOW_DAYS], days[-WINDOW_DAYS:]
    new_c, old_c = (_by_key(w[-1].score["components"]) for w in (now, then))
    items: list[dict[str, Any]] = [dict(i) for i in extra]
    whole: dict[tuple[str, str], _Effect] = {}
    for e in _effects(now, then, floor):
        if e.key and hide(e.key):
            m = whole.setdefault((e.component["key"], e.kind), _Effect(e.kind, e.component, ""))
            m.points += e.points
            continue
        if e.kind == "adjustment":
            a, b = (sum(d.score["adjustment"] for d in w) / WINDOW_DAYS for w in (now, then))
            why = f"It averaged {_signed(a)} points this week and {_signed(b)} the week before."
            items.append({"label": e.component["label"], "points": e.points, "why": why, "kind": e.kind})
            continue
        c, o = new_c[e.component["key"]], old_c[e.component["key"]]
        if not e.key:
            item = {"label": c["label"], "why": _component_why(e, c, o, floor)}
        else:
            i, j = _by_key(c["inputs"]).get(e.key), _by_key(o["inputs"]).get(e.key)
            if e.kind == "reading":
                why = _reading_why(e.points, *(_through(w, e.component["key"], e.key) for w in (now, then)))
            else:
                why = _data_why(e, i, j, floor)
            item = {"label": _name(i or j or {"key": e.key, "label": c["label"]}), "why": why}
        items.append({**item, "points": e.points, "kind": e.kind, "fresher": e.fresher > 0})
    for (key, kind), e in whole.items():
        c, o = new_c[key], old_c[key]
        items.append({"label": c["label"], "why": _component_why(e, c, o, floor), "points": e.points, "kind": kind})

    after, before = (round(sum(d.value for d in w) / WINDOW_DAYS, 1) for w in (now, then))
    measured = round(sum(i["points"] for i in items if i["kind"] != "reading"), 1)
    items = [i for i in items if abs(i["points"]) >= 0.005]
    groups = [_split([i for i in items if (i["points"] > 0) is up]) for up in (True, False)]
    flat = []
    for named, rest in groups:
        flat += [*named, *([{"points": sum(r["points"] for r in rest)}] if rest else [])]
    for item, t in zip(flat, _tenths([i["points"] for i in flat], round((after - before) * 10)), strict=True):
        item["points"] = t / 10
    out: dict[str, Any] = {
        "now": after,
        "before": before,
        "change": round(after - before, 1),
        # The part of the change that is about the measuring, not the person.
        "measured": measured,
    }
    at = 0
    for side, (named, rest) in zip(("increases", "decreases"), groups, strict=True):
        at += len(named)
        small = flat[at]["points"] if rest else 0.0
        at += bool(rest)
        shown = [i for i in named if i["points"]]
        out[side] = {
            "total": round(sum(i["points"] for i in shown) + small, 1),
            "items": [
                {
                    "label": i["label"],
                    "points": i["points"],
                    "why": i["why"],
                    "kind": ("new_data" if i.get("fresher") else "old_data") if i["kind"] == "data" else i["kind"],
                }
                for i in shown
            ],
            "smaller": {"count": len(rest), "points": small} if small else None,
        }
    return out


def periods(day: date) -> dict[str, str]:
    """The two weeks compared, for the page's label."""
    return {
        "from": (day - timedelta(days=WINDOW_DAYS - 1)).isoformat(),
        "to": day.isoformat(),
        "before_from": (day - timedelta(days=2 * WINDOW_DAYS - 1)).isoformat(),
        "before_to": (day - timedelta(days=WINDOW_DAYS)).isoformat(),
    }
