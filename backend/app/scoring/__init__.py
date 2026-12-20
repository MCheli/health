"""Scoring: the default config, the engine and a validator for edited configs."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from app.scoring.defaults import default_config
from app.scoring.engine import compute_day

__all__ = ["compute_day", "default_config", "validate_config"]

AGGS = {"latest", "mean", "sum", "std", "ratio_sum"}
SCORE_TYPES = {"piecewise", "bp_category", "distance_to_target", "ratio_to_baseline", "seasonal_target"}


class ConfigError(ValueError):
    pass


def _num(v: Any, where: str, lo: float | None = None, hi: float | None = None) -> float:
    if isinstance(v, bool) or not isinstance(v, int | float):
        raise ConfigError(f"{where}: expected a number")
    if lo is not None and v < lo:
        raise ConfigError(f"{where}: must be at least {lo}")
    if hi is not None and v > hi:
        raise ConfigError(f"{where}: must be at most {hi}")
    return float(v)


def _points(points: Any, where: str) -> None:
    if not isinstance(points, list) or len(points) < 2:
        raise ConfigError(f"{where}: needs at least two [x, score] points")
    for i, p in enumerate(points):
        if not (isinstance(p, list) and len(p) == 2):
            raise ConfigError(f"{where}[{i}]: expected [x, score]")
        _num(p[0], f"{where}[{i}][0]")
        _num(p[1], f"{where}[{i}][1]", 0, 100)


def _input(spec: Any, where: str) -> None:
    if not isinstance(spec, Mapping):
        raise ConfigError(f"{where}: expected an object")
    for key in ("key", "metric"):
        if not isinstance(spec.get(key), str) or not spec[key]:
            raise ConfigError(f"{where}.{key}: required")
    _num(spec.get("half_life_days", 3), f"{where}.half_life_days", 0.1, 3650)
    _num(spec.get("weight", 1.0), f"{where}.weight", 0, 100)
    if spec.get("agg", "latest") not in AGGS:
        raise ConfigError(f"{where}.agg: one of {sorted(AGGS)}")
    if "zero_over_zero" in spec:
        _num(spec["zero_over_zero"], f"{where}.zero_over_zero", 0, 10)
    if "window_days" in spec:
        _num(spec["window_days"], f"{where}.window_days", 1, 365)
    score = spec.get("score")
    if score is None:
        return
    kind = score.get("type") if isinstance(score, Mapping) else None
    if kind not in SCORE_TYPES:
        raise ConfigError(f"{where}.score.type: one of {sorted(SCORE_TYPES)}")
    if kind in ("piecewise", "distance_to_target", "ratio_to_baseline"):
        _points(score.get("points"), f"{where}.score.points")
    if kind == "distance_to_target" and score.get("target") is not None:
        _num(score["target"], f"{where}.score.target", 1, 2000)
    if kind == "seasonal_target":
        t = score.get("targets_by_month")
        if not (isinstance(t, list) and len(t) == 12):
            raise ConfigError(f"{where}.score.targets_by_month: twelve numbers")
        for i, v in enumerate(t):
            _num(v, f"{where}.score.targets_by_month[{i}]", 1, 1440)
    if kind == "bp_category":
        cats = score.get("categories")
        if not isinstance(cats, list) or not cats:
            raise ConfigError(f"{where}.score.categories: required")
        for i, c in enumerate(cats):
            _num(c.get("score"), f"{where}.score.categories[{i}].score", 0, 100)


def validate_config(config: Any) -> dict:
    """Raise ConfigError with a readable path if `config` can't be scored; return it."""
    if not isinstance(config, Mapping):
        raise ConfigError("config: expected an object")
    _num(config.get("floor", 20), "floor", 0, 100)
    _num(config.get("ai_adjust_limit", 5), "ai_adjust_limit", 0, 20)
    _num(config.get("freshness_grace_days", 1), "freshness_grace_days", 0, 7)
    scores = config.get("scores")
    if not isinstance(scores, list) or {s.get("key") for s in scores} != {"physical", "mental"}:
        raise ConfigError("scores: exactly one 'physical' and one 'mental'")
    for s in scores:
        comps = s.get("components")
        if not isinstance(comps, list) or not comps:
            raise ConfigError(f"{s['key']}.components: at least one")
        if sum(_num(c.get("weight"), f"{s['key']}.{c.get('key')}.weight", 0, 100) for c in comps) <= 0:
            raise ConfigError(f"{s['key']}: component weights add up to 0")
        for c in comps:
            where = f"{s['key']}.{c.get('key')}"
            if not isinstance(c.get("key"), str):
                raise ConfigError(f"{where}.key: required")
            for i, spec in enumerate(c.get("inputs", [])):
                _input(spec, f"{where}.inputs[{i}]")
            if c.get("ai_input") is not None:
                _input(c["ai_input"], f"{where}.ai_input")
    return dict(config)
