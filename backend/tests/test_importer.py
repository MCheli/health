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
    assert "sleep_hours" not in m  # Apple sleep is per night (readers.apple_sleep_night)
    # Worn all day with steps synced: totals with no samples are zeros, not missing.
    assert m["exercise_min"] == 0 and m["flights"] == 0 and m["stand_hours"] == 0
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
    def span(a, b, state):
        return {"from": a, "to": b, "state": state}

    data = {
        "presence": {
            "person.x": {
                "spans": [
                    span("00:00:00", "08:00:00", "home"),
                    span("08:00:00", "09:00:00", "Work"),
                    span("09:00:00", "11:00:00", "not_home"),
                    span("11:00:00", "12:00:00", "Synthetic Place"),
                    span("12:00:00", "00:00:00", "home"),
                ]
            }
        }
    }
    out = readers.read_home_assistant(data, "person.x", ["work"])
    assert out == {"away_hours": 4.0, "outing_hours": 3.0, "named_place_hours": 1.0, "presence_hours": 24.0}
    assert all(isinstance(k, str) and "Place" not in k for k in out)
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


# ------------------------------------------------------------------ home tidiness (chore tracker)

TIDY = {
    "machine": "mac-mini",
    "source": "chore-tracker",
    "date": "2026-05-04",
    "rubric_version": "home-v1",
    "rooms": [
        {"room": "kitchen", "rating": 60, "reason": "synthetic reason one"},
        {"room": "office", "rating": 85, "reason": "synthetic reason two"},
        {"room": "bedroom", "rating": 70.0, "reason": "synthetic reason three"},
    ],
    "average": 71.7,
}


def test_home_tidiness_is_the_mean_of_the_messier_half():
    r = readers.read_home_tidiness(TIDY)  # 60, 70, 85 -> the two lowest
    assert r is not None
    assert r.value == pytest.approx(65) and (r.rooms, r.counted) == (3, 2) and r.rubric_version == "home-v1"
    messy = {"rooms": [{"rating": 40}, {"rating": 120}, {"rating": True}, {"rating": "x"}, "room", {"rating": 0}]}
    r = readers.read_home_tidiness(messy)  # valid: 40, 0 -> the lower one
    assert r is not None and r.value == 0.0 and (r.rooms, r.counted) == (2, 1) and r.rubric_version == ""


@pytest.mark.parametrize(
    "ratings, expected",
    [
        ([65, 25, 35, 95], 30.0),  # 4 rooms: the two lowest; a clean room can't offset two messy ones
        ([50], 50.0),
        ([80, 20, 50], 35.0),  # 3 rooms: the lower two
        ([10, 20, 30, 40, 50], 20.0),  # 5 rooms: the lower three
    ],
)
def test_messier_half(ratings, expected):
    data = {"rooms": [{"room": f"r{i}", "rating": v} for i, v in enumerate(ratings)]}
    assert readers.read_home_tidiness(data).value == pytest.approx(expected)


def test_chore_backlog_metrics():
    assert readers.read_chore_backlog({"open_chores": 3, "oldest_open_chore_days": 41, "chore_days_waiting": 89}) == {
        "chores_open": 3.0,
        "chores_oldest_days": 41.0,
        "chores_waiting_days": 89.0,
    }
    assert readers.read_chore_backlog({"open_chores": 0}) == {"chores_open": 0.0}
    assert readers.read_chore_backlog(TIDY) == {}  # home-v1 file: unknown, not zero
    assert readers.read_chore_backlog({"open_chores": True, "oldest_open_chore_days": -1}) == {}


def test_home_tidiness_without_valid_rooms_is_none():
    assert readers.read_home_tidiness({}) is None
    assert readers.read_home_tidiness({"rooms": [{"room": "kitchen", "rating": -5}]}) is None


def _scores(detail):
    scores_ = detail.get("scores", detail)
    return list(scores_.values()) if isinstance(scores_, dict) else scores_


def _tidy_tree(root, day, data, manifest_status="ok"):
    import json

    mini = root / "mac-mini" / f"{day.year}" / day.isoformat()
    mini.mkdir(parents=True)
    (mini / "home-tidiness.json").write_text(json.dumps(data))
    (mini / "manifest.json").write_text(json.dumps({"sources": {"home-tidiness": {"status": manifest_status}}}))


async def test_import_stores_tidiness_as_the_home_rating(db, tmp_path):
    from app.importer import ImportOptions, owner_user, run_import
    from app.models import AIRating

    _tidy_tree(tmp_path, DAY, TIDY)
    opts = ImportOptions(raw=tmp_path, owner_email="owner@example.com", since=DAY, until=DAY)
    _run, stats = await run_import(db, opts, DAY)
    owner = await owner_user(db, "owner@example.com")
    rows = (await db.scalars(select(AIRating).where(AIRating.owner_id == owner.id))).all()
    assert len(rows) == 1
    r = rows[0]
    assert (r.day, r.component, r.model, r.rubric_version) == (DAY, "home", "chore-tracker", "home-v1")
    assert r.value == pytest.approx(65.0)
    assert r.evidence == "3 rooms rated; mean of the messier 2"  # counts only: no room names, no reasons
    assert stats.ai_ratings == 1 and stats.sources["chore-tracker"] == 1

    # The day's mental score now has a fresh Home > tidiness input from the rating.
    score = await db.scalar(select(DailyScore).where(DailyScore.owner_id == owner.id, DailyScore.day == DAY))
    mental = next(s for s in _scores(score.detail) if s["key"] == "mental")
    home = next(c for c in mental["components"] if c["key"] == "home")
    tidiness = next(i for i in home["inputs"] if i["key"] == "tidiness")
    assert tidiness["raw"] == pytest.approx(65.0) and tidiness["last_day"] == DAY.isoformat()

    # Re-import with a newer file for the same day replaces the rating instead of adding one.
    _tidy_tree(tmp_path / "again", DAY, {**TIDY, "rooms": TIDY["rooms"][:1]})
    await run_import(db, ImportOptions(raw=tmp_path / "again", owner_email=owner.email, since=DAY, until=DAY), DAY)
    fresh = select(AIRating).where(AIRating.owner_id == owner.id).execution_options(populate_existing=True)
    rows = (await db.scalars(fresh)).all()
    assert [(r.value, r.evidence) for r in rows] == [(60.0, "1 room rated; mean of the messier 1")]


async def test_import_stores_the_open_chores_and_scores_home_from_them(db, tmp_path):
    from app.importer import ImportOptions, owner_user, run_import

    data = {
        **TIDY,
        "rubric_version": "home-v2",
        "open_chores": 3,
        "oldest_open_chore_days": 41,
        "chore_days_waiting": 89,
    }
    _tidy_tree(tmp_path, DAY, data)
    await run_import(db, ImportOptions(raw=tmp_path, owner_email="owner@example.com", since=DAY, until=DAY), DAY)
    owner = await owner_user(db, "owner@example.com")
    rows = await db.execute(
        select(DailyMetric.metric, DailyMetric.value, DailyMetric.source).where(
            DailyMetric.owner_id == owner.id, DailyMetric.day == DAY, DailyMetric.metric.like("chores_%")
        )
    )
    assert sorted(rows.all()) == [
        ("chores_oldest_days", 41.0, "chore_tracker"),
        ("chores_open", 3.0, "chore_tracker"),
        ("chores_waiting_days", 89.0, "chore_tracker"),
    ]
    score = await db.scalar(select(DailyScore).where(DailyScore.owner_id == owner.id, DailyScore.day == DAY))
    mental = next(s for s in _scores(score.detail) if s["key"] == "mental")
    home = next(c for c in mental["components"] if c["key"] == "home")
    assert {i["key"]: i["score"] for i in home["inputs"]} == {"tidiness": 65.0, "open_chores": 20.0, "chore_days": 0.0}
    assert home["value"] == pytest.approx(0.7 * 65 + 0.15 * 20, abs=0.1)

    # A later file without the fields (chore tracker couldn't read Tasks) clears them, not zero.
    _tidy_tree(tmp_path / "again", DAY, TIDY)
    await run_import(db, ImportOptions(raw=tmp_path / "again", owner_email=owner.email, since=DAY, until=DAY), DAY)
    left = await db.scalar(
        select(DailyMetric.metric).where(DailyMetric.owner_id == owner.id, DailyMetric.metric == "chores_open")
    )
    assert left is None


async def test_import_skips_tidiness_when_the_source_failed(db, tmp_path):
    from app.importer import ImportOptions, owner_user, run_import
    from app.models import AIRating

    _tidy_tree(tmp_path, DAY, TIDY, manifest_status="error")
    await run_import(db, ImportOptions(raw=tmp_path, owner_email="owner@example.com", since=DAY, until=DAY), DAY)
    owner = await owner_user(db, "owner@example.com")
    assert await db.scalar(select(func.count()).select_from(AIRating).where(AIRating.owner_id == owner.id)) == 0
