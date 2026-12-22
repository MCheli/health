"""Recent increases and decreases: the points add up to the score's move, and each cause is named
as what it is. All numbers are made up."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from app.models import Share
from app.scoring import default_config
from app.scoring.engine import compute_day
from app.scoring.movers import ScoredDay, _reading_why, _tenths, explain_change
from app.services import configs, scores
from tests.conftest import OWNER

END = date(2026, 6, 30)
FLOOR = 20


def _days(series, key="physical", adjustments=None, n=14, end=END):
    cfg = default_config()
    out = []
    for k in range(n - 1, -1, -1):
        d = end - timedelta(days=k)
        s = compute_day(cfg, series, d, (adjustments or {}).get(d)).as_dict()["scores"][key]
        out.append(ScoredDay(d, s, s["value"]))
    return out


def _daily(value, days=60, until=END):
    f = value if callable(value) else (lambda ago: value)
    first = (END - until).days
    return sorted((END - timedelta(days=k), float(f(k))) for k in range(first, days))


def _items(result):
    return {i["label"]: i for side in ("increases", "decreases") for i in result[side]["items"]}


def _adds_up(result):
    assert result["increases"]["total"] >= 0 >= result["decreases"]["total"]
    assert result["increases"]["total"] + result["decreases"]["total"] == pytest.approx(result["change"])
    assert result["now"] - result["before"] == pytest.approx(result["change"])
    for side in ("increases", "decreases"):
        small = (result[side]["smaller"] or {"points": 0})["points"]
        assert sum(i["points"] for i in result[side]["items"]) + small == pytest.approx(result[side]["total"])


def test_a_real_change_is_named_with_both_readings():
    # Resting rate 84 until a week ago, then 76; everything else steady.
    series = {
        "resting_hr": _daily(lambda ago: 76 if ago < 7 else 84),
        "steps": _daily(7000),
        "body_fat_pct": _daily(20),
    }
    r = explain_change(_days(series), FLOOR)
    _adds_up(r)
    item = _items(r)["Resting heart rate"]
    assert item["kind"] == "reading" and item["points"] > 0
    assert item["why"] == "Averaging 76 bpm, down from 84 a week earlier."
    assert r["decreases"]["items"] == [] and r["decreases"]["total"] == 0


def test_points_match_the_formula():
    # Exercise 0 -> 150 minutes a week scores 0 -> 100 at 40 % of a part that is 15 % of the score.
    series = {"exercise_min": [(END - timedelta(days=k), 150.0 if k in (0, 7) else 0.0) for k in range(30)][::-1]}
    days = _days(series)
    # Every window of 7 days holds one 150: 13 days ago there was none yet.
    assert [d.score["components"][4]["inputs"][0]["score"] for d in days] == [0.0] * 6 + [100.0] * 8
    r = explain_change(days, FLOOR)
    # 6 of the 7 pairs moved by 100: 0.15 * 0.4 * 100 * 6 / 7 = 5.14.
    assert _items(r)["Exercise"]["points"] == pytest.approx(5.1)
    _adds_up(r)


def test_old_data_is_not_a_change_in_health():
    # The last pressure reading is 12 days old and scored under the floor, so fading raises the score.
    until = END - timedelta(days=12)
    series = {"bp_systolic": _daily(150, until=until), "bp_diastolic": _daily(95, until=until)}
    r = explain_change(_days(series), FLOOR)
    _adds_up(r)
    item = _items(r)["Blood pressure"]
    assert item["kind"] == "old_data" and item["points"] > 0
    assert item["why"].startswith("No new reading since Jun 18") and "isn’t an improvement" in item["why"]


def test_first_readings_are_new_data():
    r = explain_change(_days({"body_fat_pct": _daily(16, days=5)}), FLOOR)
    _adds_up(r)
    item = _items(r)["Body fat"]
    assert item["kind"] == "new_data" and item["points"] > 0
    assert item["why"] == "First readings, scoring 85 of 100. Before them this counted as the low default of 20."


def test_readings_back_after_a_long_gap():
    series = {"body_fat_pct": [(END - timedelta(days=200), 16.0), *_daily(16, days=5)]}
    item = _items(explain_change(_days(series), FLOOR))["Body fat"]
    assert item["kind"] == "new_data" and item["why"].startswith("Readings are back, scoring 85 of 100.")


def test_newer_low_reading_that_lowers_the_score_is_no_setback():
    series = {"vo2_max": [(END - timedelta(days=60), 26.0), (END - timedelta(days=3), 26.0)]}
    item = _items(explain_change(_days(series), FLOOR))["VO2 max"]
    assert item["kind"] == "new_data" and item["points"] < 0 and "isn’t a setback" in item["why"]


def test_a_small_step_at_the_end_of_a_big_week_quotes_the_weeks():
    # 28 until the last day of the week before (39.5), then 40.
    points = [(END - timedelta(days=k), 40.0 if k < 7 else 39.5 if k == 7 else 28.0) for k in range(20)]
    series = {"vo2_max": points[::-1]}
    item = _items(explain_change(_days(series), FLOOR))["VO2 max"]
    assert item["why"] == "Over the whole week it averaged 40.0, up from 29.6 the week before."


def _day(key, raw, score, note=""):
    return {"key": key, "label": key, "raw": raw, "raw_2": None, "score": score, "note": note, "freshness": 1.0}


@pytest.mark.parametrize(
    ("points", "now", "then", "why"),
    [
        # The total of a week, and a newest figure that is back where it was.
        (
            -1,
            [_day("exercise_minutes", r, r / 1.5) for r in (90, 90, 150)],
            [_day("exercise_minutes", 150, 100)] * 3,
            "Over the whole week its 7-day total averaged 110 minutes, down from 150 the week before. It is back at 150 now.",
        ),
        # A capped score can rise while the plain average falls: then no direction is claimed.
        (
            1,
            [_day("time_outside", r, min(100, r)) for r in (90, 90, 80)],
            [_day("time_outside", r, min(100, r)) for r in (300, 10, 80)],
            "It scored higher over the week as a whole. The newest figure is 80 minutes a day.",
        ),
        (
            1,
            [_day("wake_regularity", r, 100 - r) for r in (40, 40, 60)],
            [_day("wake_regularity", 60, 40)] * 3,
            "Over the whole week, wake times varied by about 47 minutes, down from 60 the week before. It is back at 60 now.",
        ),
        (
            1,
            [_day("hrv", 33.0, 85, "1.10x baseline")] * 2,
            [_day("hrv", 30.0, 60, "1.00x baseline")] * 2,
            "Averaging 33 ms, 10% above your own normal; a week earlier it was right at your own normal.",
        ),
        (
            1,
            [_day("hrv", 33.0, 85, "1.10x baseline"), _day("hrv", 27.0, 35, "0.90x baseline")],
            [_day("hrv", 27.0, 35, "0.90x baseline")] * 2,
            "Over the whole week it was right at your own normal; the week before it was 10% below. The newest figure is 27 ms.",
        ),
        (
            -1,
            [_day("places", 0.0, 0)] * 2,
            [_day("places", 2.2, 42)] * 2,
            "Adding up to 0 hours a week, down from 2.2 a week earlier.",
        ),
    ],
)
def test_reasons_read_right(points, now, then, why):
    assert _reading_why(points, now, then) == why


def test_the_measured_part_is_counted_apart():
    series = {"body_fat_pct": _daily(16, days=5), "steps": _daily(lambda ago: 9000 if ago < 7 else 5000)}
    r = explain_change(_days(series), FLOOR)
    data = sum(i["points"] for i in _items(r).values() if i["kind"] != "reading")
    assert r["measured"] == pytest.approx(data, abs=0.11) and 0 < r["measured"] < r["change"]


def test_from_estimate_to_nightly_rating():
    series = {"msg_people": _daily(4), "msg_two_way": _daily(2), "ai:connection": _daily(80, days=5)}
    r = explain_change(_days(series, "mental"), FLOOR)
    _adds_up(r)
    item = _items(r)["Connection"]
    assert item["kind"] == "source" and item["why"].startswith("Now rated by the nightly review (80 of 100).")
    # Engagement has no estimate to fall back on, so its first ratings are new data.
    r = explain_change(_days({"ai:engagement": _daily(70, days=5)}, "mental"), FLOOR)
    assert _items(r)["Engagement and tone"]["kind"] == "new_data"


def test_nightly_adjustment_is_its_own_item():
    adj = {END - timedelta(days=k): {"physical": -4.0} for k in range(3)}
    r = explain_change(_days({"steps": _daily(7000)}, adjustments=adj), FLOOR)
    _adds_up(r)
    assert [(i["kind"], i["points"]) for i in r["decreases"]["items"]] == [("adjustment", -1.7)]
    assert r["decreases"]["items"][0]["why"] == "It averaged −1.7 points this week and 0 the week before."


def test_nothing_changed():
    r = explain_change(_days({"steps": _daily(7000), "spo2": _daily(97)}), FLOOR)
    assert r["change"] == 0
    assert all(r[s] == {"total": 0, "items": [], "smaller": None} for s in ("increases", "decreases"))


def test_a_season_target_change_is_said():
    # June's target is 120 minutes, May's 90: the same time outside scores lower.
    r = explain_change(_days({"outside_min": _daily(60)}, "mental", end=date(2026, 6, 5)), FLOOR)
    item = _items(r)["Time outside"]
    assert item["points"] < 0 and item["why"].endswith("The target for the season also went from 90 to 120.")


def test_newest_figure_against_the_weeks_direction():
    # The latest reading is a little worse than a week ago, but the days between were much better.
    values = {7: 30.0, 8: 30.0, 0: 31.0}
    series = {
        "body_fat_pct": [(END - timedelta(days=k), values.get(k, 18.0 if k < 7 else 30.0)) for k in range(20)][::-1]
    }
    item = _items(explain_change(_days(series), FLOOR))["Body fat"]
    assert item["points"] > 0
    assert (
        item["why"]
        == "Over the whole week it averaged 19.9%, down from 30.0 the week before. The newest figure is 31.0."
    )


def test_hidden_inputs_are_reported_for_the_part_only():
    series = {
        "ai:home": _daily(lambda ago: 20 if ago < 6 else 80),
        "chores_open": _daily(lambda ago: 5 if ago < 6 else 0),
    }
    hide = lambda key: key.startswith(("tidiness", "open_chores"))  # noqa: E731
    r = explain_change(_days(series, "mental"), FLOOR, hide=hide)
    _adds_up(r)
    assert set(_items(r)) == {"Home"}
    assert _items(r)["Home"]["why"].startswith("This part scores")


@pytest.mark.parametrize("total", [-3, 0, 2, 7])
def test_tenths_always_add_up(total):
    values = [0.26, 0.31, -0.12, 0.44, -0.55, total / 10 - 0.34]
    out = _tenths(values, total)
    assert sum(out) == total and all(abs(o / 10 - v) <= 0.1 for o, v in zip(out, values, strict=True))


async def test_overview_has_the_movers_and_follows_the_switches(db, client_for, seeded):
    owner = seeded[0]
    o = await client_for(OWNER)
    ov = (await o.get("/api/overview")).json()
    m = ov["movers"]
    last = ov["history"][-1]["day"]
    assert m["periods"]["to"] == last and set(m) == {"periods", "physical", "mental"}
    for key in ("physical", "mental"):
        _adds_up(m[key])
        assert m[key]["now"] == pytest.approx(ov[key]["avg7"], abs=0.051)
    share = Share(owner_id=owner.id, email="viewer@example.com", physical_score=True, mental_score=True)
    db.add(share)
    await db.flush()
    v = await client_for("viewer@example.com")
    assert (await v.get("/api/overview")).json()["movers"] is None
    share.mental_details = True
    await db.flush()
    shared = (await v.get("/api/overview")).json()["movers"]
    assert set(shared) == {"periods", "mental"}
    assert not {"Room tidiness", "Open camera chores"} & set(_items(shared["mental"]))


async def test_a_new_scoring_setup_is_its_own_item(db, seeded):
    owner_id = seeded[0].id
    cfg = default_config()
    cfg["scores"][0]["components"][0]["weight"] = 90
    version = (await configs.save_new_version(db, owner_id, cfg, "Body composition counts more")).version
    history = await scores.score_history(db, owner_id)
    before = history[-1].physical
    # Only the last 3 days are scored with it.
    await scores.recompute(db, owner_id, history[-3].day, history[-1].day)
    db.expire_all()
    history = await scores.score_history(db, owner_id)
    assert [h.config_version for h in history[-4:]] == [1] + [version] * 3
    assert history[-1].physical != before
    m = await scores.recent_movers(db, owner_id, history, ["physical"])
    _adds_up(m["physical"])
    item = _items(m["physical"])["New scoring setup"]
    assert item["kind"] == "scoring" and f"version {version}" in item["why"]
    # Without 14 days in a row there is nothing to compare.
    assert await scores.recent_movers(db, owner_id, history[-13:], ["physical"]) is None
    assert await scores.recent_movers(db, owner_id, [*history[-20:-8], *history[-7:]], ["physical"]) is None
