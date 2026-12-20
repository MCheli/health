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
    evaluate_input,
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
        "self_report": 40,
        "connection": 20,
        "outdoors": 12,
        "home": 12,
        "rhythm": 8,
        "engagement": 8,
    }  # fmt: skip  (Dec 20, 2026: how you say you feel counts for more; the rest scaled into 60)
    assert sum(weights["mental"].values()) == 100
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
    a = evaluate_component(comp_spec, fresh, DAY, 20, grace=0)
    b = evaluate_component(comp_spec, stale, DAY, 20, grace=0)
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
    assert ai.value == pytest.approx(80)  # a day old is inside the one-day grace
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
    assert who5.freshness == pytest.approx(freshness(3 - 1, 14))  # one day of grace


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


def test_todays_data_isnt_faded_before_it_can_exist():
    """Today's data arrives that night, so all day every input is a day old (the scores of
    2026-12-19 had 17 inputs at age 1, "away" 100 shown as 83.5). One day of age doesn't fade."""
    cfg = default_config()
    series = daily({"steps": 10000}, end=DAY - timedelta(days=1))
    steps = next(
        i for c in compute_day(cfg, series, DAY).scores["physical"].components for i in c.inputs if i.key == "steps"
    )
    assert steps.age_days == 1 and steps.freshness == 1.0 and steps.value == pytest.approx(100)
    two_days = daily({"steps": 10000}, end=DAY - timedelta(days=2))
    older = next(
        i for c in compute_day(cfg, two_days, DAY).scores["physical"].components for i in c.inputs if i.key == "steps"
    )
    assert older.freshness == pytest.approx(freshness(1, 3))
    cfg["freshness_grace_days"] = 0  # the owner can turn it off
    off = next(
        i for c in compute_day(cfg, series, DAY).scores["physical"].components for i in c.inputs if i.key == "steps"
    )
    assert off.freshness == pytest.approx(freshness(1, 3))


def test_a_week_with_no_tasks_added_or_done_is_kept_up_not_missing():
    cfg = default_config()
    home = next(c for c in cfg["scores"][1]["components"] if c["key"] == "home")
    spec = next(i for i in home["inputs"] if i["key"] == "chores")
    spec["weight"] = 0.4  # off in the defaults (it counts every to-do, not the house); still works when on
    series = daily({"tasks_completed": 0, "tasks_created": 0})
    chores = next(i for i in evaluate_component(home, series, DAY, 20).inputs if i.key == "chores")
    assert chores.raw == pytest.approx(1.0) and chores.score == pytest.approx(100)
    spec["zero_over_zero"] = 0.5
    chores = next(i for i in evaluate_component(home, series, DAY, 20).inputs if i.key == "chores")
    assert chores.raw == pytest.approx(0.5)


def _home(cfg=None):
    cfg = cfg or default_config()
    return next(c for c in cfg["scores"][1]["components"] if c["key"] == "home")


def test_home_is_tidiness_and_open_camera_chores_not_all_to_dos():
    home = _home()
    weights = {i["key"]: i["weight"] for i in home["inputs"]}
    assert weights == {"tidiness": 0.7, "open_chores": 0.15, "chore_days": 0.15, "chores": 0}
    # A busy to-do week no longer lifts Home: only the house inputs are evaluated.
    series = daily({"tasks_completed": 9, "tasks_created": 3, "chores_open": 0, "chores_waiting_days": 0})
    series["ai:home"] = [(DAY, 100.0)]
    result = evaluate_component(home, series, DAY, 20)
    assert [i.key for i in result.inputs] == ["tidiness", "open_chores", "chore_days"]
    assert result.value == pytest.approx(100)


@pytest.mark.parametrize("open_chores, score", [(0, 100), (1, 60), (2, 35), (3, 20), (4, 10), (5, 5), (6, 0), (9, 0)])
def test_open_chore_anchors(open_chores, score):
    spec = next(i for i in _home()["inputs"] if i["key"] == "open_chores")
    r = evaluate_input(spec, {"chores_open": [(DAY, float(open_chores))]}, DAY, 20)
    assert r.score == pytest.approx(score)


@pytest.mark.parametrize(
    "days, score", [(0, 100), (1, 100 - 20 / 3), (3, 80), (7, 60), (14, 40), (30, 15), (45, 7.5), (60, 0), (120, 0)]
)
def test_chore_days_anchors(days, score):
    spec = next(i for i in _home()["inputs"] if i["key"] == "chore_days")
    r = evaluate_input(spec, {"chores_waiting_days": [(DAY, float(days))]}, DAY, 20)
    assert r.score == pytest.approx(score)


def test_a_messy_house_with_a_long_backlog_scores_low_at_home():
    """Synthetic: messier half 30, three chores open that have waited 80 days between them."""
    series = {"ai:home": [(DAY, 30.0)], "chores_open": [(DAY, 3.0)], "chores_waiting_days": [(DAY, 80.0)]}
    assert evaluate_component(_home(), series, DAY, 20).value == pytest.approx(0.7 * 30 + 0.15 * 20 + 0.15 * 0)
    # The same rooms with one chore done the next day score much better.
    quick = {"ai:home": [(DAY, 30.0)], "chores_open": [(DAY, 1.0)], "chores_waiting_days": [(DAY, 1.0)]}
    assert evaluate_component(_home(), quick, DAY, 20).value > 35


def test_outdoors_uses_time_outside_not_hours_away():
    """An office day is 12-13 hours away indoors; time away no longer scores as outdoors."""
    cfg = default_config()
    outdoors = next(c for c in cfg["scores"][1]["components"] if c["key"] == "outdoors")
    metrics = {i["metric"] for i in outdoors["inputs"]}
    assert metrics == {"outside_min", "outing_hours", "steps"}
    office_week = daily({"outside_min": 5, "outing_hours": 1.5, "steps": 6000, "away_hours": 12.5})
    comp = evaluate_component(outdoors, office_week, DAY, 20)
    assert comp.inputs[0].key == "time_outside" and comp.inputs[0].score < 20


def test_sleep_and_wake_come_from_the_house():
    cfg = default_config()
    rhythm = next(c for c in cfg["scores"][1]["components"] if c["key"] == "rhythm")
    keys = {i["key"]: i for i in rhythm["inputs"]}
    assert keys["wake_regularity"]["metric"] == "wake_min" and keys["late_screen"]["weight"] == 0
    recovery = next(c for c in cfg["scores"][0]["components"] if c["key"] == "recovery")
    assert next(i for i in recovery["inputs"] if i["key"] == "sleep")["metric"] == "in_bed_hours"
    series = daily({"in_bed_hours": 9.0, "wake_min": 360, "bedtime_min": 600, "late_screen_min": 0})
    comp = evaluate_component(rhythm, series, DAY, 20)
    assert [i.key for i in comp.inputs] == ["wake_regularity", "bedtime_regularity", "sleep_rhythm"]
    assert comp.value == pytest.approx(100)


def test_validate_config_checks_grace_and_zero_over_zero():
    cfg = default_config()
    cfg["freshness_grace_days"] = 30
    with pytest.raises(ConfigError, match="freshness_grace_days"):
        validate_config(cfg)
    cfg = default_config()
    cfg["scores"][1]["components"][3]["inputs"][1]["zero_over_zero"] = "x"
    with pytest.raises(ConfigError, match="zero_over_zero"):
        validate_config(cfg)
