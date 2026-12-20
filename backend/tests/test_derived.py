"""Signals derived from several dumps: near-home jitter, time outside, the night from the house,
Apple sleep by night, true zeros. All data synthetic; shapes follow the collector's files."""

from __future__ import annotations

from datetime import date
from zoneinfo import ZoneInfo

import pytest

from app.importer import _timing, derived, readers

TZ = ZoneInfo("America/New_York")
DAY = date(2026, 5, 4)
P = "person.x"
NEAR = "Next Door Zone"
BED = ("master_bedroom", "master_bathroom")


def span(a: str, b: str, state: str) -> dict:
    return {"from": a + ":00", "to": b + ":00", "state": state}


def ha(presence: list[dict], rooms: dict[str, list[str]] | None = None) -> dict:
    """A Home Assistant day: the person's spans and motion "on" starts (HH:MM) per sensor."""
    return {
        "presence": {P: {"spans": presence}},
        "rooms": {
            eid: {"spans": [{"from": t + ":00", "to": t + ":30", "state": "on"} for t in times]}
            for eid, times in (rooms or {}).items()
        },
    }


def every(start_h: int, end_h: int, step_min: int = 20) -> list[str]:
    return [f"{m // 60:02d}:{m % 60:02d}" for m in range(start_h * 60, end_h * 60, step_min)]


# ------------------------------------------------------------------------------ presence


def test_near_home_zone_with_indoor_motion_is_home_not_a_visit():
    """A five-hour span in the zone next door while the kitchen and hall keep firing (real days:
    14-286 motion starts in such spans; 0-2 while really away)."""
    day = ha(
        [span("00:00", "12:00", "home"), span("12:00", "17:00", NEAR), span("17:00", "00:00", "home")],
        {"binary_sensor.kitchen_motion": every(12, 17), "binary_sensor.hall_motion": every(12, 17, 45)},
    )
    spans = derived.presence_spans(day, P, [NEAR])
    assert {s for _, _, s in spans} == {"home"}
    m = derived.presence_metrics(spans, ["work"])
    assert m["away_hours"] == 0 and m["named_place_hours"] == 0
    # Without the near-home setting it reads as five hours at a named place (the old numbers).
    assert derived.presence_metrics(derived.presence_spans(day, P, []), ["work"])["named_place_hours"] == 5


def test_a_quiet_daytime_span_next_door_is_a_real_visit_and_overnight_is_home():
    day = ha(
        [
            span("00:00", "06:00", NEAR),  # overnight: asleep at home, the phone drifts
            span("06:00", "11:00", "home"),
            span("11:00", "13:00", NEAR),  # quiet house: really next door
            span("13:00", "13:02", NEAR),  # passing through
            span("13:02", "00:00", "home"),
        ],
        {"binary_sensor.kitchen_motion": ["06:10", "07:00"]},
    )
    spans = derived.presence_spans(day, P, [NEAR])
    assert [s for _, _, s in spans] == ["home", "home", NEAR, "home", "home"]
    assert derived.presence_metrics(spans, [])["named_place_hours"] == pytest.approx(2)


def test_near_home_zones_are_found_from_pass_throughs_without_naming_them_anywhere():
    leaving = ha([span("00:00", "08:00", "home"), span("08:00", "08:01", NEAR), span("08:01", "00:00", "not_home")])
    other = ha([span("00:00", "09:00", "home"), span("09:00", "12:00", "Friends"), span("12:00", "00:00", "home")])
    assert derived.near_home_zones([leaving, leaving, other], P) == set()  # two days aren't enough
    assert derived.near_home_zones([leaving, leaving, leaving, other], P) == {NEAR}


def test_duplicate_entities_of_one_sensor_count_once_and_outdoor_ones_never():
    day = ha(
        [span("00:00", "00:00", "home")],
        {
            "binary_sensor.dining_motion": ["05:33", "05:35"],
            "binary_sensor.hue_motion_sensor_5_motion": ["05:33", "05:35"],
            "binary_sensor.front_door_person_detected": ["05:34"],
            "binary_sensor.driveway_motion": ["05:36"],
        },
    )
    motion = derived.indoor_motion(day, BED)
    assert len(motion) == 2 and len({m.sensor for m in motion}) == 1


# ------------------------------------------------------------------------------ time outside


def test_time_outside_counts_walking_away_but_not_the_office():
    health = {"by_hour": {"steps": {"09": 3000, "13": 600, "18": 2000}}, "workouts": []}
    day = ha(
        [
            span("00:00", "09:00", "home"),
            span("09:00", "10:00", "not_home"),  # walking
            span("10:00", "17:00", "Work"),  # the office: indoors, 600 steps there don't count
            span("17:00", "00:00", "home"),
        ],
        {"binary_sensor.kitchen_motion": every(18, 19, 3)},  # home in the evening, indoors
    )
    spans = derived.presence_spans(day, P, [])
    out = derived.time_outside(health, 0.0, spans, day)
    assert out["outside_walk_min"] == pytest.approx(30)  # 3000 steps at 100 a minute
    assert out["outside_daylight_min"] == 0 and out["outside_min"] == pytest.approx(30)


def test_time_outside_at_home_when_moving_and_the_indoor_sensors_are_quiet():
    health = {"by_hour": {"steps": {"10": 1500, "11": 1500}}}
    day = ha(
        [span("00:00", "00:00", "home")],
        {"binary_sensor.kitchen_motion": every(11, 12, 3)},
    )
    out = derived.time_outside(health, None, derived.presence_spans(day, P, []), day)
    # 10:00 has no indoor motion (yard); 11:00 has 20 starts for 1500 steps (indoors).
    assert out["outside_home_min"] == pytest.approx(15) and out["outside_min"] == pytest.approx(15)


def test_time_outside_takes_the_largest_source_and_needs_some_source():
    health = {"workouts": [{"activity": "hiking", "minutes": 120, "route": {"points": 10}}]}
    out = derived.time_outside(health, 179.0, None, None)
    assert out["outside_min"] == 179 and out["outside_workout_min"] == 120
    assert derived.time_outside(None, None, None, None) == {}
    assert "outside_min" not in derived.time_outside({"steps": 10}, None, None, None)
    indoor = {"workouts": [{"activity": "cycling", "location": "indoor", "minutes": 30}]}
    assert derived.time_outside(indoor, 0.0, None, None)["outside_min"] == 0


# ------------------------------------------------------------------------------ the night


def evening(last_downstairs: str, bed: str, end: str = "00:00", **extra) -> dict:
    return ha(
        [span("00:00", end, "home")],
        {
            "binary_sensor.kitchen_motion": [*every(18, 21, 15), last_downstairs],
            "binary_sensor.hall_motion": [last_downstairs],
            "binary_sensor.master_bedroom_motion": [bed],
            **extra,
        },
    )


def morning(first_bed: str, first_downstairs: str, **extra) -> dict:
    return ha(
        [span("00:00", "00:00", "home")],
        {
            "binary_sensor.master_bedroom_motion": ["00:00", first_bed],
            "binary_sensor.master_bathroom_motion": [first_bed],
            "binary_sensor.kitchen_motion": [first_downstairs, *every(8, 12, 30)],
            "binary_sensor.hall_motion": [first_downstairs],
            **extra,
        },
    )


def test_night_in_bed_from_the_last_activity_downstairs_to_the_first_in_the_morning():
    n = derived.night(evening("21:50", "22:05"), morning("06:40", "06:55"), P, [], BED)
    assert n.reason == "ok"
    assert n.bed == -(2 * 60 - 5)  # 22:05 the evening before (bedroom after the last downstairs)
    assert n.wake == 6 * 60 + 40  # the bedroom/bathroom routine before going downstairs
    assert n.metrics() == {"wake_min": 400.0, "bedtime_min": 22 * 60 + 5 - 720.0, "in_bed_hours": 8.58}


def test_a_pet_blip_at_night_doesnt_wake_anyone_and_a_trip_downstairs_does():
    pet = morning("06:40", "06:55", **{"binary_sensor.dining_motion": ["03:30"]})
    assert derived.night(evening("21:50", "22:05"), pet, P, [], BED).wake == 400
    up = morning(
        "06:40", "06:55", **{"binary_sensor.dining_motion": ["02:30"], "binary_sensor.stairs_motion": ["02:31"]}
    )
    # Two rooms at 02:30 is someone up; the night is read as the quiet stretch over 03:00-04:00.
    n = derived.night(evening("21:50", "22:05"), up, P, [], BED)
    assert n.bed == 2 * 60 + 31 and n.wake == 400


def test_messages_sent_late_push_the_bedtime_and_a_night_away_is_unknown():
    n = derived.night(evening("21:50", "22:05"), morning("06:40", "06:55"), P, [], BED, sent_prev=["23:40:10"])
    assert n.bed == -20 and n.wake == 400  # 23:40
    away = morning("06:40", "06:55")
    away["presence"][P]["spans"] = [span("00:00", "09:00", "not_home"), span("09:00", "00:00", "home")]
    n = derived.night(evening("21:50", "22:05"), away, P, [], BED)
    assert n.reason == "away" and n.metrics() == {}


def test_the_evening_before_must_be_complete_for_a_bedtime():
    """The first import of a day reads a file that stops at ~22:46; a bedtime at that edge waits
    for the next night's complete file. The wake time is still known."""
    cut = evening("22:40", "22:41", end="22:46")
    n = derived.night(cut, morning("06:40", "06:55"), P, [], BED)
    assert n.bed is None and n.wake == 400 and "in_bed_hours" not in n.metrics()
    assert derived.night(None, morning("06:40", "06:55"), P, [], BED).reason == "no house data"


def test_bedroom_lights_out_marks_the_bedtime_when_there_is_a_light():
    prev = evening("20:00", "20:10")
    prev["rooms"]["light.master_bedroom"] = {"spans": [span("20:10", "23:15", "on")]}
    n = derived.night(prev, morning("06:40", "06:55"), P, [], BED)
    assert n.bed == -45  # 23:15


# ------------------------------------------------------------------------------ Apple Health


def night_file(segments: list[tuple[str, str, str]]) -> dict:
    return {"sleep": [{"summary": {}, "segments": [{"start": a, "end": b, "stage": s} for a, b, s in segments]}]}


def test_apple_sleep_is_counted_once_on_the_morning_it_ends():
    """Health Auto Export files a night under both days it touches (real: 22:08-00:29 under the
    first day, 23:53-03:49 under the second). Before: 2.2 h + 3.7 h on two days."""
    first = night_file([("22:08", "23:53", "core"), ("23:53", "00:29", "deep")])
    second = night_file([("23:53", "00:29", "deep"), ("00:29", "03:49", "core")])
    assert readers.apple_sleep_night(None, first) is None  # nothing ended on the first day
    assert readers.apple_sleep_night(first, second) == pytest.approx((3 * 60 + 49 + 60 + 52) / 60, abs=0.01)


def test_apple_sleep_whose_evening_part_is_only_in_the_morning_file():
    """Real: the evening file ends awake at 23:46; the morning file starts 23:46 and wraps."""
    evening_ = night_file([("21:14", "22:08", "core"), ("22:08", "23:46", "awake")])
    morning_ = night_file([("23:46", "00:16", "core"), ("00:16", "06:57", "rem")])
    assert readers.apple_sleep_night(evening_, morning_) == pytest.approx((54 + 14 + 6 * 60 + 57) / 60, abs=0.01)


def test_true_zero_only_when_worn_and_synced_and_first_steps_after_four():
    worn = {"steps": 3000, "movement": {"first_steps": "00:13", "watch_worn": True}}
    m = readers.read_health(DAY, worn, TZ).metrics
    assert m["daylight_min"] == 0 and m["exercise_min"] == 0
    assert "first_movement_min" not in m  # 00:13 is the night before, not waking up
    gap = {"movement": {"first_steps": "07:00", "watch_worn": True}}  # steps didn't sync: unknown
    m = readers.read_health(DAY, gap, TZ).metrics
    assert "daylight_min" not in m and m["first_movement_min"] == 420
    off = {"steps": 3000, "movement": {"watch_worn": False}}
    assert "daylight_min" not in readers.read_health(DAY, off, TZ).metrics


def test_timing_empty_is_unknown_not_zero(tmp_path):
    (tmp_path / "app-usage.json").write_text('{"total_active_seconds": 0}')
    assert _timing({"sources": {"timing": {"status": "empty"}}}, tmp_path) is None
    assert _timing(None, tmp_path) is None  # an old day with no manifest and no time
    (tmp_path / "app-usage.json").write_text('{"total_active_seconds": 600}')
    assert _timing({"sources": {"timing": {"status": "ok"}}}, tmp_path) == {"total_active_seconds": 600}


def test_sent_times_are_times_only():
    data = {"messages": [{"time": "21:00:01", "from_me": True, "text": "synthetic"}, {"time": "22:00:00"}]}
    assert readers.sent_times(data) == ["21:00:01"]
