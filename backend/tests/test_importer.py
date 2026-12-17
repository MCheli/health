"""Readers and the importer on synthetic dumps. Checks that only counts are kept."""

from __future__ import annotations

from datetime import date
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import func, select, text

from app.importer import readers, source_ok
from app.models import BloodPressureReading, DailyMetric, DailyScore, MoodEntry

TZ = ZoneInfo("America/New_York")
DAY = date(2026, 5, 4)


def test_read_health_maps_numbers_and_summaries():
    data = {
        "steps": 6000,
        "resting_heart_rate_bpm": {"avg": 61.5, "min": 60, "max": 63, "n": 3},
        "walking_heart_rate_bpm": 101,
        "hrv_sdnn_ms": {"avg": 33.2, "min": 20, "max": 50, "n": 5},
        "time_in_daylight_min": 44,
        "body": {"weight_lb": {"value": 180.2, "time": "07:00", "source": "x"}, "vo2_max": {"value": 41.0}},
        "movement": {"first_steps": "07:15", "last_steps": "22:40", "watch_worn": True},
        "sleep": [{"summary": {"asleep_hours": 6.5}}, {"summary": {"asleep_hours": 0.5}}],
        "workouts": [
            {"activity": "traditional_strength_training", "minutes": 30},
            {"activity": "walking", "minutes": 20},
        ],
        "blood_pressure": [
            {"time": "08:00", "systolic": 118, "diastolic": 76, "pulse": 64, "source": "cuff"},
            {"time": "x"},
        ],
    }
    out = readers.read_health(DAY, data, TZ)
    m = out.metrics
    assert m["steps"] == 6000 and m["resting_hr"] == 61.5 and m["walking_hr"] == 101
    assert m["weight_lb"] == 180.2 and m["vo2_max"] == 41.0 and m["daylight_min"] == 44
    assert m["first_movement_min"] == 7 * 60 + 15 and m["watch_worn"] == 1.0
    assert m["sleep_hours"] == 7.0
    assert m["workouts"] == 2 and m["strength_sessions"] == 1 and m["workout_min"] == 50
    assert len(out.bp) == 1 and out.bp[0].systolic == 118 and out.bp[0].taken_at.tzinfo is not None


def test_a_day_without_workouts_is_a_real_zero():
    m = readers.read_health(DAY, {"steps": 100}, TZ).metrics
    assert m["strength_sessions"] == 0 and m["workouts"] == 0
    assert "strength_sessions" not in readers.read_health(DAY, {}, TZ).metrics


@pytest.mark.parametrize(
    "payload",
    [
        [{"time": "21:00", "valence": 0.4, "kind": "dailyMood", "labels": ["calm"]}],
        {"data": [{"start": "2026-05-04T21:00:00-04:00", "valence": 0.4, "kind": "Daily Mood"}]},
        [{"date": "2026-05-04 21:00:00", "valence": 0.4, "kind": "daily_mood"}],
    ],
)
def test_state_of_mind_shapes(payload):
    moods = readers.read_state_of_mind(DAY, payload, TZ)
    assert len(moods) == 1
    assert moods[0].valence == 0.4 and moods[0].kind == "daily_mood"


def test_state_of_mind_skips_out_of_range():
    assert readers.read_state_of_mind(DAY, [{"valence": 3}, {"valence": None}, "x"], TZ) == []


def test_imessage_keeps_counts_never_names_or_text():
    data = {
        "conversations": [
            {"name": "Synthetic A", "kind": "direct", "participants": ["Synthetic A"], "messages": 10, "from_me": 4},
            {"name": "Synthetic B", "kind": "direct", "participants": ["Synthetic B"], "messages": 3, "from_me": 3},
            {
                "name": "Group",
                "kind": "group",
                "participants": ["Synthetic A", "Synthetic C"],
                "messages": 7,
                "from_me": 0,
            },
        ],
        "messages": [{"text": "synthetic secret text", "sender": "Synthetic A"}],
    }
    out = readers.read_imessage(data)
    assert out == {
        "msg_messages": 20.0,
        "msg_people": 3.0,
        "msg_two_way": 1.0,
        "msg_direct_conversations": 2.0,
        "msg_group_conversations": 1.0,
        "msg_sent_share": pytest.approx(7 / 20),
    }
    assert all(isinstance(v, float) for v in out.values())


def test_home_assistant_hours_without_place_names():
    data = {
        "presence": {
            "person.x": {
                "seconds_by_state": {
                    "home": 72000,
                    "not_home": 7200,
                    "Work": 3600,
                    "Synthetic Place": 3600,
                    "unavailable": 10,
                }
            }
        }
    }
    out = readers.read_home_assistant(data, "person.x", ["work"])
    assert out == {"away_hours": 4.0, "named_place_hours": 1.0, "presence_hours": 24.0}
    assert readers.read_home_assistant(data, "person.other", []) == {}


def test_app_usage_tasks_and_transcripts():
    assert readers.read_app_usage(
        {"total_active_seconds": 600, "by_hour": [{"hour": "23", "seconds": 120}, {"hour": "10", "seconds": 480}]}
    ) == {
        "screen_min": 10.0,
        "late_screen_min": 2.0,
    }
    assert readers.read_tasks({"counts": {"created": 2, "completed": 3}, "open_at_end_of_day": {"personal": 9}}) == {
        "tasks_created": 2.0,
        "tasks_completed": 3.0,
        "tasks_open_personal": 9.0,
    }
    text_ = "# t\n\n10:00:01 — Room: words\n10:00:30 — Room: more\n11:15:00 — Room: x\nnot a line\n"
    assert readers.read_transcript(text_) == {"speech_lines": 3.0, "speech_minutes": 2.0}


def test_manifest_status_decides_whether_a_source_counts():
    assert source_ok(None, "imessage")
    assert source_ok({"sources": {"imessage": {"status": "empty"}}}, "imessage")
    assert not source_ok({"sources": {"imessage": {"status": "unavailable"}}}, "imessage")


async def test_import_counts_and_scores(db, seeded):
    owner, stats, today, _root = seeded
    assert stats.days_seen == 90 and stats.days_with_health == 90
    assert stats.bp_readings > 0 and stats.mood_entries > 0
    days = await db.scalar(select(func.count(func.distinct(DailyMetric.day))).where(DailyMetric.owner_id == owner.id))
    assert days == 90
    scored = await db.scalar(select(func.count()).select_from(DailyScore).where(DailyScore.owner_id == owner.id))
    assert scored == 90
    latest = await db.scalar(select(DailyScore).where(DailyScore.owner_id == owner.id, DailyScore.day == today))
    assert 0 < latest.physical_coverage <= 1 and 0 < latest.mental_coverage <= 1
    assert latest.config_version == 1


async def test_import_stores_no_text_from_the_dumps(db, seeded):
    """Synthetic names and transcript lines appear in the raw tree and nowhere in the database."""
    for needle in ("Synthetic Person", "synthetic line", "Synthetic Friend House", "Demo"):
        for table, column in (("daily_metrics", "metric"), ("daily_metrics", "source"), ("daily_scores", "detail::text"),
                              ("mood_entries", "labels::text"), ("bp_readings", "device")):  # fmt: skip
            hit = await db.scalar(text(f"SELECT count(*) FROM {table} WHERE {column} LIKE :n"), {"n": f"%{needle}%"})
            assert hit == 0, (needle, table)


async def test_reimport_is_idempotent(db, seeded):
    from app.importer import ImportOptions, run_import
    from app.seed import DEMO_PERSON_ENTITY

    owner, _stats, today, root = seeded
    before = await db.scalar(select(func.count()).select_from(DailyMetric).where(DailyMetric.owner_id == owner.id))
    bp_before = await db.scalar(select(func.count()).select_from(BloodPressureReading))
    moods_before = await db.scalar(select(func.count()).select_from(MoodEntry))
    await run_import(db, ImportOptions(raw=root, owner_email=owner.email, ha_person=DEMO_PERSON_ENTITY), today)
    assert (
        await db.scalar(select(func.count()).select_from(DailyMetric).where(DailyMetric.owner_id == owner.id)) == before
    )
    assert await db.scalar(select(func.count()).select_from(BloodPressureReading)) == bp_before
    assert await db.scalar(select(func.count()).select_from(MoodEntry)) == moods_before
