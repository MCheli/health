"""Turn daily metric series into the two scores, their components and their coverage.

Pure functions, no database: `compute_day(config, series, day)` takes

    series: {metric: [(date, value), ...]}   sorted by date, at most one value per day

and returns a DayResult with, per score (physical, mental), each component's value, coverage and
the inputs behind it. The database layer (app.services.scores) builds the series and stores
the result with the config version.

Freshness: an input's data ages from the last day it has a value. With c = 0.5 ** (age / half
life) its contribution is  c * score + (1 - c) * floor.  An input with no data at all counts as
the floor with c = 0. Coverage is the weight-averaged c, so a score made of stale data says so.

Grace: a day's data arrives that night (the collectors run at 22:45-22:50 and the import at 23:30),
so until then every input of today is a day old. The first `freshness_grace_days` (default 1) of
age don't fade, so today isn't marked down for data that can't exist yet.
"""

from __future__ import annotations

import bisect
import math
import statistics
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

Series = Mapping[str, Sequence[tuple[date, float]]]

# Beyond this many half-lives an input counts as missing (c would be under 0.1 %).
MAX_HALF_LIVES = 10
# Days of age that don't fade (see the module docstring).
DEFAULT_GRACE_DAYS = 1


@dataclass
class InputResult:
    key: str
    label: str
    weight: float
    raw: float | None  # the aggregated measurement (e.g. 7-day average), None if missing
    raw_2: float | None
    score: float | None  # 0-100 against the reference, before freshness
    freshness: float  # c, 0..1
    value: float  # after freshness
    last_day: date | None
    age_days: int | None
    reference: str = ""
    note: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "label": self.label,
            "weight": self.weight,
            "raw": _round(self.raw),
            "raw_2": _round(self.raw_2),
            "score": _round(self.score),
            "freshness": round(self.freshness, 4),
            "value": round(self.value, 2),
            "last_day": self.last_day.isoformat() if self.last_day else None,
            "age_days": self.age_days,
            "reference": self.reference,
            "note": self.note,
        }


@dataclass
class ComponentResult:
    key: str
    label: str
    weight: float
    value: float
    coverage: float  # 0..1
    source: str  # "formula", "ai" or "none"
    inputs: list[InputResult] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "label": self.label,
            "weight": self.weight,
            "value": round(self.value, 2),
            "coverage": round(self.coverage, 4),
            "source": self.source,
            "inputs": [i.as_dict() for i in self.inputs],
        }


@dataclass
class ScoreResult:
    key: str
    label: str
    base: float  # weighted components, before the AI adjustment
    adjustment: float
    value: float  # final, 0..100
    coverage: float  # 0..1
    components: list[ComponentResult]

    def as_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "label": self.label,
            "base": round(self.base, 2),
            "adjustment": round(self.adjustment, 2),
            "value": round(self.value, 2),
            "coverage": round(self.coverage, 4),
            "components": [c.as_dict() for c in self.components],
        }


@dataclass
class DayResult:
    day: date
    scores: dict[str, ScoreResult]

    def as_dict(self) -> dict[str, Any]:
        return {"day": self.day.isoformat(), "scores": {k: v.as_dict() for k, v in self.scores.items()}}


def _round(v: float | None) -> float | None:
    return None if v is None else round(v, 3)


def freshness(age_days: float, half_life_days: float) -> float:
    """c = 0.5 ** (age / half-life); 1.0 for today's data."""
    if half_life_days <= 0:
        return 1.0 if age_days <= 0 else 0.0
    return 0.5 ** (max(age_days, 0) / half_life_days)


def faded(score: float, c: float, floor: float) -> float:
    """value = c * score + (1 - c) * floor"""
    return c * score + (1 - c) * floor


def piecewise(x: float, points: Sequence[Sequence[float]]) -> float:
    """Linear interpolation through (x, score) points; flat beyond the ends. Points may run in
    either direction of x but must be sorted by x."""
    pts = sorted((float(a), float(b)) for a, b in points)
    if x <= pts[0][0]:
        return pts[0][1]
    if x >= pts[-1][0]:
        return pts[-1][1]
    xs = [p[0] for p in pts]
    i = bisect.bisect_right(xs, x)
    (x0, y0), (x1, y1) = pts[i - 1], pts[i]
    if x1 == x0:
        return y1
    return y0 + (y1 - y0) * (x - x0) / (x1 - x0)


def bp_category(systolic: float, diastolic: float, categories: Sequence[Mapping]) -> tuple[float, str]:
    """The first category both numbers are under (worse number decides)."""
    for cat in categories:
        s_below, d_below = cat.get("systolic_below"), cat.get("diastolic_below")
        s_ok = s_below is None or systolic < s_below
        d_ok = d_below is None or diastolic < d_below
        if s_ok and d_ok:
            return float(cat["score"]), str(cat["label"])
    last = categories[-1]
    return float(last["score"]), str(last["label"])


def _window(points: Sequence[tuple[date, float]], end: date, days: int) -> list[float]:
    start = end - timedelta(days=days - 1)
    return [v for d, v in points if start <= d <= end]


def _last_on_or_before(points: Sequence[tuple[date, float]], day: date) -> date | None:
    days = [d for d, _ in points]
    i = bisect.bisect_right(days, day)
    return days[i - 1] if i else None


def _aggregate(spec: Mapping, series: Series, day: date) -> tuple[float | None, float | None, date | None]:
    """(value, second value, the last day with data) for an input as of `day`.

    The aggregate is taken over the window ending at the input's own last data day, so a reading
    from ten days ago still has a value; its age then lowers it through freshness.
    """
    metric = spec["metric"]
    points = series.get(metric, ())
    last = _last_on_or_before(points, day)
    if last is None:
        return None, None, None
    agg = spec.get("agg", "latest")
    window = int(spec.get("window_days", 1))
    if agg == "latest":
        return dict(points)[last], None, last
    values = _window(points, last, window)
    if agg == "mean":
        v1 = statistics.fmean(values) if values else None
        v2 = None
        if spec.get("metric_2"):
            p2 = series.get(spec["metric_2"], ())
            w2 = _window(p2, last, window)
            v2 = statistics.fmean(w2) if w2 else None
            if v2 is None:
                return None, None, None
        return v1, v2, last
    if agg == "sum":
        return float(sum(values)), None, last
    if agg == "std":
        if len(values) < int(spec.get("min_points", 2)):
            return None, None, None
        return statistics.pstdev(values), None, last
    if agg == "ratio_sum":
        # sum(metric) / sum(metric_2) over the window; both from the same days.
        p2 = series.get(spec["metric_2"], ())
        num = sum(values)
        den = sum(_window(p2, last, window))
        if den <= 0:
            # Nothing added: done some is "ahead" (1.0); none done either is "kept up", a real
            # value (zero_over_zero, default 1.0), not missing data.
            return (1.0 if num > 0 else float(spec.get("zero_over_zero", 1.0))), None, last
        return num / den, None, last
    raise ValueError(f"unknown agg {agg!r}")


def _score_input(
    spec: Mapping, raw: float, raw_2: float | None, series: Series, day: date, last: date
) -> tuple[float | None, str]:
    s = spec["score"]
    kind = s["type"]
    if kind == "piecewise":
        return piecewise(raw, s["points"]), ""
    if kind == "bp_category":
        if raw_2 is None:
            return None, "no diastolic reading"
        value, label = bp_category(raw, raw_2, s["categories"])
        return value, label
    if kind == "distance_to_target":
        target = s.get("target")
        if not target:
            return None, "no target set"
        pct = abs(raw - float(target)) / float(target) * 100
        return piecewise(pct, s["points"]), f"{pct:.1f}% from target"
    if kind == "ratio_to_baseline":
        points = series.get(spec["metric"], ())
        base_days = int(s.get("baseline_days", 60))
        base_vals = _window(points, last, base_days)
        if len(base_vals) < int(s.get("min_baseline_points", 14)):
            return None, "baseline still building"
        base = statistics.fmean(base_vals)
        if base <= 0:
            return None, "no baseline"
        ratio = raw / base
        return piecewise(ratio, s["points"]), f"{ratio:.2f}x baseline"
    if kind == "seasonal_target":
        target = float(s["targets_by_month"][day.month - 1])
        return min(100.0, max(0.0, raw / target * 100)), f"target {target:.0f}"
    raise ValueError(f"unknown score type {kind!r}")


def evaluate_input(
    spec: Mapping, series: Series, day: date, floor: float, grace: float = DEFAULT_GRACE_DAYS
) -> InputResult:
    weight = float(spec.get("weight", 1.0))
    raw, raw_2, last = _aggregate(spec, series, day)
    base = InputResult(
        key=spec["key"],
        label=spec.get("label", spec["key"]),
        weight=weight,
        raw=raw,
        raw_2=raw_2,
        score=None,
        freshness=0.0,
        value=float(floor),
        last_day=last,
        age_days=None,
        reference=spec.get("reference", ""),
    )
    if raw is None or last is None:
        base.note = "no data"
        return base
    half_life = float(spec.get("half_life_days", 3))
    age = (day - last).days
    base.age_days = age
    faded_age = max(0, age - grace)
    if faded_age > MAX_HALF_LIVES * half_life:
        base.note = "too old"
        return base
    score, note = _score_input(spec, raw, raw_2, series, day, last)
    base.note = note
    if score is None:
        return base
    score = min(100.0, max(0.0, score))
    c = freshness(faded_age, half_life)
    base.score = score
    base.freshness = c
    base.value = faded(score, c, floor)
    return base


def _active(spec: Mapping) -> bool:
    if float(spec.get("weight", 1.0)) <= 0:
        return False
    s = spec.get("score", {})
    return not (s.get("type") == "distance_to_target" and not s.get("target"))


def evaluate_component(
    spec: Mapping, series: Series, day: date, floor: float, grace: float = DEFAULT_GRACE_DAYS
) -> ComponentResult:
    weight = float(spec["weight"])
    ai = spec.get("ai_input")
    if ai:
        ai_spec = {**ai, "weight": 1.0, "score": {"type": "piecewise", "points": [[0, 0], [100, 100]]}}
        r = evaluate_input(ai_spec, series, day, floor, grace)
        if r.age_days is not None and r.age_days <= int(ai.get("max_age_days", 7)) and r.score is not None:
            return ComponentResult(spec["key"], spec["label"], weight, r.value, r.freshness, "ai", [r])
    inputs = [i for i in spec.get("inputs", []) if _active(i)]
    if not inputs:
        return ComponentResult(spec["key"], spec["label"], weight, float(floor), 0.0, "none", [])
    results = [evaluate_input(i, series, day, floor, grace) for i in inputs]
    total_w = sum(r.weight for r in results)
    value = sum(r.weight * r.value for r in results) / total_w
    coverage = sum(r.weight * r.freshness for r in results) / total_w
    cap = spec.get("formula_cap") if ai else None
    if cap is not None:
        value = min(value, float(cap))
    source = "formula" if coverage > 0 else "none"
    return ComponentResult(spec["key"], spec["label"], weight, value, coverage, source, results)


def evaluate_score(
    spec: Mapping,
    series: Series,
    day: date,
    floor: float,
    adjustment: float = 0.0,
    limit: float = 5.0,
    grace: float = DEFAULT_GRACE_DAYS,
) -> ScoreResult:
    comps = [evaluate_component(c, series, day, floor, grace) for c in spec["components"]]
    total_w = sum(c.weight for c in comps) or 1.0
    base = sum(c.weight * c.value for c in comps) / total_w
    coverage = sum(c.weight * c.coverage for c in comps) / total_w
    adj = max(-limit, min(limit, adjustment or 0.0))
    value = max(0.0, min(100.0, base + adj))
    return ScoreResult(spec["key"], spec["label"], base, adj, value, coverage, comps)


def compute_day(
    config: Mapping, series: Series, day: date, adjustments: Mapping[str, float] | None = None
) -> DayResult:
    floor = float(config.get("floor", 20))
    limit = float(config.get("ai_adjust_limit", 5))
    grace = float(config.get("freshness_grace_days", DEFAULT_GRACE_DAYS))
    adjustments = adjustments or {}
    scores = {
        s["key"]: evaluate_score(s, series, day, floor, adjustments.get(s["key"], 0.0), limit, grace)
        for s in config["scores"]
    }
    return DayResult(day, scores)


# ---------------------------------------------------------------------------------------------
# Change over time


def rolling_mean(points: Sequence[tuple[date, float]], day: date, days: int = 7) -> float | None:
    vals = _window(points, day, days)
    return statistics.fmean(vals) if vals else None


def trend_per_month(points: Sequence[tuple[date, float]], day: date, days: int = 90) -> float | None:
    """Least-squares slope over the last `days`, in points per 30 days."""
    pts = [(d, v) for d, v in points if day - timedelta(days=days - 1) <= d <= day]
    if len(pts) < 14:
        return None
    xs = [(d - pts[0][0]).days for d, _ in pts]
    ys = [v for _, v in pts]
    mx, my = statistics.fmean(xs), statistics.fmean(ys)
    den = sum((x - mx) ** 2 for x in xs)
    if den == 0:
        return None
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True)) / den
    return slope * 30


def change_summary(points: Sequence[tuple[date, float]], day: date) -> dict[str, float | None]:
    """7-day average now, the 7-day average 30 days earlier, their difference and the 90-day
    trend in points per month."""
    now = rolling_mean(points, day)
    then = rolling_mean(points, day - timedelta(days=30))
    change = None if now is None or then is None else now - then
    trend = trend_per_month(points, day)
    return {
        "avg7": None if now is None else round(now, 2),
        "avg7_30_days_ago": None if then is None else round(then, 2),
        "change_30d": None if change is None else round(change, 2),
        "trend_per_month": None if trend is None or math.isnan(trend) else round(trend, 2),
    }
