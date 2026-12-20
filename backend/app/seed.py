"""Synthetic data only: a fake raw-dump tree and a demo owner, for tests, screenshots and local
development. Nothing here comes from a real person; every number is drawn from a seeded random
generator around generic population values.

    python -m app.seed --raw /tmp/synthetic-raw --owner demo@example.com --days 400 [--import]

writes <raw>/iphone-health, <raw>/mac-mini and <raw>/house-transcripts in the same layout as the
real dumps, then (with --import) runs the importer on them and adds a few synthetic check-ins,
AI ratings and a review so every page has something to show.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import random
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

SYNTHETIC_PEOPLE = [f"Synthetic Person {i}" for i in range(1, 13)]
DEMO_PERSON_ENTITY = "person.demo"


def _walk(rng: random.Random, value: float, lo: float, hi: float, step: float, drift: float = 0.0) -> float:
    return min(hi, max(lo, value + rng.gauss(drift, step)))


def generate_raw(root: Path, start: date, days: int, seed: int = 7) -> dict[str, int]:
    """Write `days` days of synthetic dumps from `start`. Returns file counts per source."""
    rng = random.Random(seed)
    counts = {"health": 0, "imessage": 0, "home_assistant": 0, "app_usage": 0, "tasks": 0, "transcripts": 0}
    rhr, hrv, weight, fat, vo2 = 74.0, 32.0, 190.0, 24.0, 38.0
    for i in range(days):
        day = start + timedelta(days=i)
        season = 0.5 + 0.5 * math.sin((day.timetuple().tm_yday - 80) / 365 * 2 * math.pi)
        progress = i / max(days - 1, 1)  # a slow improvement over the period
        rhr = _walk(rng, rhr, 55, 90, 0.8, -0.01)
        hrv = _walk(rng, hrv, 15, 60, 1.2, 0.01)
        weight = _walk(rng, weight, 160, 220, 0.3, -0.01)
        fat = _walk(rng, fat, 14, 32, 0.08, -0.004)
        health: dict = {
            "date": day.isoformat(),
            "timezone": "America/New_York",
            "source": "synthetic",
            "steps": int(max(800, rng.gauss(5500 + 2500 * progress + 1500 * season, 2200))),
            "walking_running_km": round(rng.uniform(1, 8), 2),
            "flights_climbed": rng.randint(0, 15),
            "active_energy_kcal": rng.randint(200, 800),
            "basal_energy_kcal": rng.randint(1700, 2100),
            "exercise_minutes": max(0, int(rng.gauss(14 + 12 * progress, 12))),
            "stand_hours": rng.randint(6, 14),
            "heart_rate_bpm": {"avg": round(rhr + 12, 1), "min": int(rhr - 8), "max": int(rhr + 70), "n": 900},
            "resting_heart_rate_bpm": int(round(rhr)),
            "walking_heart_rate_bpm": int(round(rhr + 32 + rng.gauss(0, 3))),
            "hrv_sdnn_ms": {"avg": round(hrv, 1), "min": int(hrv * 0.5), "max": round(hrv * 1.8, 1), "n": 6},
            "blood_oxygen_pct": {"avg": round(rng.uniform(95, 98.5), 1), "min": 92, "max": 100, "n": 30},
            "movement": {
                "first_steps": f"{int(rng.gauss(7.2, 0.6)):02d}:{rng.randint(0, 59):02d}",
                "last_steps": f"{rng.randint(20, 23):02d}:{rng.randint(0, 59):02d}",
                "watch_worn": True,
            },
            "metrics_with_data": 18,
        }
        if rng.random() < 0.7:
            health["time_in_daylight_min"] = int(max(0, rng.gauss(25 + 90 * season, 25)))
        if i % 9 == 0:
            vo2 = _walk(rng, vo2, 30, 52, 0.6, 0.05)
            health.setdefault("body", {})["vo2_max"] = {"value": round(vo2, 1), "time": "09:00", "source": "Synthetic"}
        if i % 6 == 0:
            body = health.setdefault("body", {})
            body["weight_lb"] = {"value": round(weight, 1), "time": "07:30", "source": "Synthetic scale"}
            body["body_fat_pct"] = {"value": round(fat, 1), "time": "07:30", "source": "Synthetic scale"}
        if rng.random() < 0.35:
            # One morning's sleep, the shape Health Auto Export writes (HH:MM segments).
            end_h = rng.randint(5, 7)
            segs = [
                {"start": "00:30", "end": f"{end_h - 1:02d}:00", "hours": end_h - 1.5, "stage": "core"},
                {"start": f"{end_h - 1:02d}:00", "end": f"{end_h:02d}:00", "hours": 1.0, "stage": "rem"},
            ]
            health["sleep"] = [{"summary": {"asleep_hours": end_h - 0.5}, "segments": segs}]
        if rng.random() < 0.15 + 0.2 * progress:
            kind = rng.choice(["traditional_strength_training", "walking", "cycling"])
            health["workouts"] = [{"activity": kind, "minutes": rng.randint(20, 60), "start": "18:00"}]
        if i > days - 60 and rng.random() < 0.5:
            sys_ = int(rng.gauss(122 - 6 * progress, 6))
            health["blood_pressure"] = [
                {
                    "time": "08:05",
                    "systolic": sys_,
                    "diastolic": int(rng.gauss(79, 4)),
                    "source": "Synthetic cuff",
                    "pulse": 70,
                }
            ]
        if i > days - 21 and rng.random() < 0.6:
            health["state_of_mind"] = [
                {
                    "time": "20:30",
                    "valence": round(rng.uniform(-0.3, 0.8), 2),
                    "kind": "dailyMood",
                    "labels": ["calm"],
                    "associations": ["work"],
                }
            ]
        _write(root / "iphone-health" / f"{day.year}" / day.isoformat() / "health.json", health)
        counts["health"] += 1

        mini = root / "mac-mini" / f"{day.year}" / day.isoformat()
        convs = []
        for name in rng.sample(SYNTHETIC_PEOPLE, rng.randint(0, 6)):
            n = rng.randint(1, 30)
            convs.append(
                {
                    "name": name,
                    "kind": "direct",
                    "participants": [name],
                    "service": "iMessage",
                    "messages": n,
                    "from_me": rng.randint(0, n),
                }
            )
        _write(
            mini / "imessage.json",
            {
                "machine": "synthetic",
                "date": day.isoformat(),
                "counts": {"messages": sum(c["messages"] for c in convs)},
                "conversations": convs,
                "messages": [],
            },
        )
        counts["imessage"] += 1
        # Home until mid-morning, out for 2-10 hours (part of it at a friend's), home again; indoor
        # motion in the evening and the morning, the bedroom at night (the collector's shape).
        leave = rng.randint(9, 11) * 3600
        away = int(rng.uniform(2, 10) * 3600)
        named = int(away * rng.choice([0, 0, 0.3, 0.5]))
        back = leave + away

        def hms(sec: int) -> str:
            return "00:00:00" if sec >= 86400 else f"{sec // 3600:02d}:{sec % 3600 // 60:02d}:{sec % 60:02d}"

        spans = [
            {"from": "00:00:00", "to": hms(leave), "state": "home"},
            {"from": hms(leave), "to": hms(back - named), "state": "not_home"},
        ]
        if named:
            spans.append({"from": hms(back - named), "to": hms(back), "state": "Synthetic Friend House"})
        spans.append({"from": hms(back), "to": "00:00:00", "state": "home"})
        totals = {"home": 86400 - away, "not_home": away - named, "Synthetic Friend House": named}
        wake = int(rng.gauss(6.8, 0.4) * 3600)
        bed = int(rng.gauss(22.5, 0.5) * 3600)
        kitchen = [{"from": hms(t), "to": hms(t + 60), "state": "on"} for t in range(wake + 600, wake + 3600, 600)]
        kitchen += [{"from": hms(t), "to": hms(t + 60), "state": "on"} for t in range(back, bed, 1200)]
        hall = [{"from": hms(t + 60), "to": hms(t + 120), "state": "on"} for t in (wake + 600, bed - 300)]
        bedroom = [{"from": hms(t), "to": hms(t + 60), "state": "on"} for t in (wake - 600, wake, bed)]
        _write(mini / "home-assistant.json", {
            "presence": {DEMO_PERSON_ENTITY: {"name": "Demo", "spans": spans, "seconds_by_state": totals}},
            "rooms": {
                "binary_sensor.kitchen_motion": {"spans": kitchen},
                "binary_sensor.hall_motion": {"spans": hall},
                "binary_sensor.master_bedroom_motion": {"spans": bedroom},
            },
        })  # fmt: skip
        counts["home_assistant"] += 1
        late = rng.choice([0, 0, 600, 1800, 3600])
        _write(mini / "app-usage.json", {
            "total_active_seconds": rng.randint(3600, 9 * 3600),
            "by_hour": [{"hour": "10", "seconds": 3000}, {"hour": "23", "seconds": late}],
        })  # fmt: skip
        counts["app_usage"] += 1
        created, completed = rng.randint(0, 6), rng.randint(0, 6)
        _write(
            mini / "tasks.json",
            {
                "counts": {"created": created, "completed": completed, "canceled": 0, "pushed": 0},
                "open_at_end_of_day": {"personal": rng.randint(5, 30)},
            },
        )
        counts["tasks"] += 1
        _write(
            mini / "manifest.json",
            {"sources": {s: {"status": "ok"} for s in ("imessage", "home-assistant", "timing", "tasks")}},
        )
        if i > days - 30:
            lines = [
                f"{h:02d}:{m:02d}:00 — Room: synthetic line"
                for h in range(8, 22)
                for m in range(0, 60, 7)
                if rng.random() < 0.3
            ]
            path = root / "house-transcripts" / f"{day.year}" / f"{day.isoformat()}.md"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("# Synthetic transcript\n\n" + "\n".join(lines) + "\n", encoding="utf-8")
            counts["transcripts"] += 1
    return counts


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


async def seed_extras(owner_email: str, today: date, seed: int = 7) -> None:
    """Synthetic WHO-5 check-ins, AI ratings and one review, then recompute."""
    from sqlalchemy import select

    from app.db.session import AsyncSessionLocal
    from app.models import AIRating, AIReview, CheckIn, User
    from app.services import scores

    rng = random.Random(seed)
    async with AsyncSessionLocal() as db:
        owner = await db.scalar(select(User).where(User.email == owner_email))
        if owner is None:
            raise SystemExit("run the import first")
        if not owner.name:
            owner.name = "Demo Owner"
        for w in range(12, 0, -1):
            answers = [rng.randint(1, 4) for _ in range(5)]
            db.add(
                CheckIn(
                    owner_id=owner.id,
                    kind="who5",
                    day=today - timedelta(days=7 * w),
                    answers=answers,
                    score=sum(answers) * 4,
                )
            )
        for d in range(10, 0, -1):
            day = today - timedelta(days=d)
            for comp, base in (("connection", 45), ("home", 60), ("engagement", 55)):
                db.add(AIRating(owner_id=owner.id, day=day, component=comp, value=float(min(100, max(0, rng.gauss(base, 10)))),
                                evidence="Synthetic evidence: counts only.", rubric_version="2026-12-17", model="synthetic"))  # fmt: skip
        db.add(AIReview(owner_id=owner.id, day=today - timedelta(days=1), model="synthetic",
                        summary="Synthetic summary for the demo: activity steady, resting heart rate a little lower than last month, two check-ins this week.",
                        physical_adjustment=1.0, mental_adjustment=-2.0, reason="Synthetic context."))  # fmt: skip
        await db.flush()
        await scores.recompute_all(db, owner.id, today)
        await db.commit()


async def _main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="python -m app.seed")
    p.add_argument("--raw", required=True)
    p.add_argument("--owner", default="demo@example.com")
    p.add_argument("--days", type=int, default=400)
    p.add_argument("--seed", type=int, default=7)
    p.add_argument("--import", dest="do_import", action="store_true")
    args = p.parse_args(argv)
    from app.config import settings

    today = datetime.now(ZoneInfo(settings.TIMEZONE)).date()
    root = Path(args.raw)
    counts = generate_raw(root, today - timedelta(days=args.days - 1), args.days, args.seed)
    print(json.dumps({"synthetic_files": counts}))
    if not args.do_import:
        return 0
    from app.db.session import AsyncSessionLocal, engine
    from app.importer import ImportOptions, run_import

    async with AsyncSessionLocal() as db:
        run, _ = await run_import(
            db, ImportOptions(raw=root, owner_email=args.owner, ha_person=DEMO_PERSON_ENTITY), today
        )
        await db.commit()
        print(json.dumps(run.stats))
    await seed_extras(args.owner, today, args.seed)
    await engine.dispose()
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(_main(sys.argv[1:])))
