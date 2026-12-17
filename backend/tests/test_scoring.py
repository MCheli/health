"""The scoring engine on synthetic series (no database)."""

from __future__ import annotations

import copy
from datetime import date, timedelta

import pytest

from app.scoring import ConfigError, default_config, validate_config
from app.scoring.engine import (
    bp_category,
    change_summary,
    compute_day,
    evaluate_component,
    faded,
    freshness,
    piecewise,
    trend_per_month,
)

DAY = date(2026, 3, 15)


def daily(metric_values: dict[str, float], days: int = 30, end: date = DAY) -> dict:
    return {m: [(end - timedelta(days=i), v) for i in range(days - 1, -1, -1)] for m, v in metric_values.items()}


def test_freshness_halves_every_half_life():
    assert freshness(0, 3) == 1.0
    assert freshness(3, 3) == pytest.approx(0.5)
    assert freshness(6, 3) == pytest.approx(0.25)
    assert freshness(14, 14) == pytest.approx(0.5)


def test_faded_moves_towards_the_floor():
    assert faded(90, 1.0, 20) == 90
    assert faded(90, 0.5, 20) == 55
    assert faded(90, 0.0, 20) == 20


def test_piecewise_interpolates_and_clamps():
    pts = [[50, 100], [60, 85], [100, 10]]
    assert piecewise(40, pts) == 100
    assert piecewise(55, pts) == pytest.approx(92.5)
    assert piecewise(120, pts) == 10


@pytest.mark.parametrize(
    ("sys_", "dia", "label"),
    [
        (115, 75, "normal"),
        (125, 75, "elevated"),
        (125, 85, "stage 1"),
        (135, 70, "stage 1"),
        (145, 70, "stage 2"),
        (118, 92, "stage 2"),
    ],
)
def test_bp_categories_worse_number_decides(sys_, dia, label):
    cats = next(
        i for c in default_config()["scores"][0]["components"] for i in c["inputs"] if i["key"] == "blood_pressure"
    )["score"]["categories"]
    assert bp_category(sys_, dia, cats)[1] == label


def test_default_config_is_valid_and_weights_match_the_plan():
    cfg = validate_config(default_config())
    weights = {s["key"]: {c["key"]: c["weight"] for c in s["components"]} for s in cfg["scores"]}
    assert weights["physical"] == {
        "body_composition": 25, "cardio_fitness": 25, "blood_pressure_vitals": 20, "recovery": 15, "activity_strength": 15,
    }  # fmt: skip
    assert weights["mental"] == {
        "self_report": 25, "connection": 25, "outdoors": 15, "home": 15, "rhythm": 10, "engagement": 10,
    }  # fmt: skip
    assert cfg["ai_adjust_limit"] == 5
    assert cfg["floor"] == 20


def test_no_data_means_the_floor_and_zero_coverage():
    result = compute_day(default_config(), {}, DAY)
    for score in result.scores.values():
        assert score.value == pytest.approx(20)
        assert score.coverage == 0


def test_missing_data_pulls_a_score_down_not_up():
    good = daily(
        {"resting_hr": 55, "walking_hr": 95, "spo2": 98, "steps": 11000, "exercise_min": 40, "strength_sessions": 1}
    )
    full = compute_day(default_config(), good, DAY).scores["physical"]
    partial = dict(good)
    partial.pop("steps")
    less = compute_day(default_config(), partial, DAY).scores["physical"]
    assert less.value < full.value
    assert less.coverage < full.coverage


def test_stale_reading_fades_with_age():
    cfg = default_config()
    fresh = {"body_fat_pct": [(DAY, 12.0)]}
    stale = {"body_fat_pct": [(DAY - timedelta(days=28), 12.0)]}
    comp_spec = cfg["scores"][0]["components"][0]
    a = evaluate_component(comp_spec, fresh, DAY, 20)
    b = evaluate_component(comp_spec, stale, DAY, 20)
    assert a.value == pytest.approx(100)
    assert b.value == pytest.approx(0.25 * 100 + 0.75 * 20)
    assert b.coverage == pytest.approx(0.25)


def test_weight_target_is_off_until_set():
    cfg = default_config()
    comp = cfg["scores"][0]["components"][0]
    series = {"body_fat_pct": [(DAY, 12.0)], "weight_lb": [(DAY, 200.0)]}
    off = evaluate_component(comp, series, DAY, 20)
    assert [i.key for i in off.inputs] == ["body_fat"]
    comp["inputs"][1]["score"]["target"] = 180
    on = evaluate_component(comp, series, DAY, 20)
    assert [i.key for i in on.inputs] == ["body_fat", "weight_vs_target"]
    assert on.value < off.value


def test_ai_rating_wins_when_recent_and_formula_is_capped_otherwise():
    cfg = default_config()
    connection = next(c for c in cfg["scores"][1]["components"] if c["key"] == "connection")
    lots = daily({"msg_people": 12, "msg_two_way": 6, "named_place_hours": 3})
    formula = evaluate_component(connection, lots, DAY, 20)
    assert formula.source == "formula"
    assert formula.value == pytest.approx(50)  # texting alone tops out at the rubric's 50
    with_ai = {**lots, "ai:connection": [(DAY - timedelta(days=1), 80.0)]}
    ai = evaluate_component(connection, with_ai, DAY, 20)
    assert ai.source == "ai"
    assert ai.value == pytest.approx(faded(80, freshness(1, 3), 20))
    old_ai = {**lots, "ai:connection": [(DAY - timedelta(days=20), 80.0)]}
    assert evaluate_component(connection, old_ai, DAY, 20).source == "formula"


def test_engagement_without_ai_is_the_floor():
    cfg = default_config()
    eng = next(c for c in cfg["scores"][1]["components"] if c["key"] == "engagement")
    r = evaluate_component(eng, {}, DAY, 20)
    assert (r.value, r.coverage, r.source) == (20, 0, "none")


def test_ai_adjustment_is_clamped_to_the_limit():
    series = daily({"resting_hr": 70})
    base = compute_day(default_config(), series, DAY).scores["physical"].value
    up = compute_day(default_config(), series, DAY, {"physical": 40}).scores["physical"]
    down = compute_day(default_config(), series, DAY, {"physical": -40}).scores["physical"]
    assert up.adjustment == 5 and up.value == pytest.approx(base + 5)
    assert down.adjustment == -5 and down.value == pytest.approx(base - 5)


def test_hrv_scores_against_own_baseline():
    cfg = default_config()
    rec = next(c for c in cfg["scores"][0]["components"] if c["key"] == "recovery")
    flat = daily({"hrv_sdnn": 30}, days=60)
    assert evaluate_component(rec, flat, DAY, 20).inputs[0].score == pytest.approx(60)
    up = {"hrv_sdnn": flat["hrv_sdnn"][:-7] + [(d, 33.0) for d, _ in flat["hrv_sdnn"][-7:]]}
    assert evaluate_component(rec, up, DAY, 20).inputs[0].score > 60
    short = daily({"hrv_sdnn": 30}, days=5)
    assert evaluate_component(rec, short, DAY, 20).inputs[0].note == "baseline still building"


def test_who5_and_mood_feed_the_self_report():
    series = {"mood_valence": [(DAY, 0.5)], "who5": [(DAY - timedelta(days=3), 60.0)]}
    comp = compute_day(default_config(), series, DAY).scores["mental"].components[0]
    assert comp.key == "self_report"
    mood, who5 = comp.inputs
    assert mood.score == pytest.approx(75)
    assert who5.score == pytest.approx(60)
    assert who5.freshness == pytest.approx(freshness(3, 14))


def test_change_summary_and_trend():
    pts = [(DAY - timedelta(days=89 - i), 30 + i * 0.2) for i in range(90)]
    s = change_summary(pts, DAY)
    assert s["change_30d"] == pytest.approx(6.0, abs=0.01)
    assert s["trend_per_month"] == pytest.approx(6.0, abs=0.01)
    assert trend_per_month(pts[:5], DAY) is None


def test_validate_config_rejects_bad_edits():
    cfg = default_config()
    bad = copy.deepcopy(cfg)
    bad["scores"][0]["components"][0]["inputs"][0]["score"]["points"] = [[1, 500], [2, 0]]
    with pytest.raises(ConfigError, match="at most 100"):
        validate_config(bad)
    bad = copy.deepcopy(cfg)
    bad["scores"] = bad["scores"][:1]
    with pytest.raises(ConfigError, match="physical"):
        validate_config(bad)
    bad = copy.deepcopy(cfg)
    bad["ai_adjust_limit"] = 50
    with pytest.raises(ConfigError, match="ai_adjust_limit"):
        validate_config(bad)
