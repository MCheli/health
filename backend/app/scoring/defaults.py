"""The default scoring config: weights, published reference ranges and freshness half-lives.

This is what a new owner starts with (config version 1). It is made only from published
references and documented design anchors; nothing in it comes from anyone's own data. The owner
edits it on the Settings page, which saves a new version in the database (never here).

Every input names its reference. Where no published cut-off exists (walking heart rate, time
outside, outings, late-night screen time), the points are labelled "design anchor" so they can be told
apart from published ones and recalibrated.

Units: heart rates in bpm, HRV in ms, body fat in %, weight in lb, minutes, hours, days.
"""

from __future__ import annotations

import copy

# Floor a component fades towards as its data ages: value = c * score + (1 - c) * FLOOR,
# c = 0.5 ** (age_days / half_life_days). Not measuring therefore costs points.
DEFAULT_FLOOR = 20

# The first day of age doesn't fade: today's data arrives that night (engine.DEFAULT_GRACE_DAYS).
FRESHNESS_GRACE_DAYS = 1

# Seasonal targets for time outside (minutes per day, January..December, northern hemisphere).
# Design anchor: shorter targets in the short days of winter.
OUTSIDE_TARGET_BY_MONTH = [30, 30, 45, 60, 90, 120, 120, 120, 90, 60, 45, 30]
DAYLIGHT_TARGET_BY_MONTH = OUTSIDE_TARGET_BY_MONTH  # earlier name, kept for readers of version 1

PHYSICAL = {
    "key": "physical",
    "label": "Physical",
    "components": [
        {
            "key": "body_composition",
            "label": "Body composition",
            "weight": 25,
            "inputs": [
                {
                    "key": "body_fat",
                    "label": "Body fat",
                    "metric": "body_fat_pct",
                    "agg": "latest",
                    "half_life_days": 14,
                    "weight": 1.0,
                    "score": {
                        "type": "piecewise",
                        # ACE categories for men: athletes 6-13 %, fitness 14-17 %,
                        # average 18-24 %, obese 25 % and over.
                        "points": [
                            [6, 100],
                            [13, 100],
                            [17, 80],
                            [24, 55],
                            [25, 40],
                            [35, 15],
                            [45, 0],
                        ],
                    },
                    "reference": "American Council on Exercise body fat categories (men)",
                },
                {
                    "key": "weight_vs_target",
                    "label": "Weight against a target",
                    "metric": "weight_lb",
                    "agg": "latest",
                    "half_life_days": 14,
                    # Off until the owner sets a target weight on the Settings page.
                    "weight": 0.5,
                    "score": {
                        "type": "distance_to_target",
                        "target": None,
                        # Percent away from the target -> score.
                        "points": [[0, 100], [5, 75], [10, 50], [20, 20], [30, 0]],
                    },
                    "reference": "Owner-set target (off by default); design anchor for distance",
                },
            ],
        },
        {
            "key": "cardio_fitness",
            "label": "Cardio fitness",
            "weight": 25,
            "inputs": [
                {
                    "key": "vo2_max",
                    "label": "VO2 max",
                    "metric": "vo2_max",
                    "agg": "latest",
                    "half_life_days": 30,
                    "weight": 0.5,
                    "score": {
                        "type": "piecewise",
                        # Cooper Institute norms, men 30-39: fair 40.5, good 44,
                        # excellent 48.3, superior 54 (ml/kg/min). 25 -> 0 is a design anchor.
                        "points": [[25, 0], [40.5, 50], [44, 65], [48.3, 80], [54, 100]],
                    },
                    "reference": "Cooper Institute VO2 max norms (men, 30-39)",
                },
                {
                    "key": "resting_hr",
                    "label": "Resting heart rate",
                    "metric": "resting_hr",
                    "agg": "mean",
                    "window_days": 7,
                    "half_life_days": 3,
                    "weight": 0.3,
                    "score": {
                        "type": "piecewise",
                        # AHA: a normal resting rate is 60-100 bpm; lower within it is fitter.
                        "points": [[50, 100], [60, 85], [70, 65], [80, 45], [90, 25], [100, 10]],
                    },
                    "reference": "American Heart Association: normal resting rate 60-100 bpm",
                },
                {
                    "key": "walking_hr",
                    "label": "Walking heart rate",
                    "metric": "walking_hr",
                    "agg": "mean",
                    "window_days": 7,
                    "half_life_days": 3,
                    "weight": 0.2,
                    "score": {
                        "type": "piecewise",
                        "points": [[90, 100], [100, 80], [110, 60], [120, 40], [130, 20]],
                    },
                    "reference": "Design anchor (lower is better)",
                },
            ],
        },
        {
            "key": "blood_pressure_vitals",
            "label": "Blood pressure and vitals",
            "weight": 20,
            "inputs": [
                {
                    "key": "blood_pressure",
                    "label": "Blood pressure (14-day average)",
                    "metric": "bp_systolic",
                    "metric_2": "bp_diastolic",
                    "agg": "mean",
                    "window_days": 14,
                    "half_life_days": 7,
                    "weight": 0.8,
                    "score": {
                        "type": "bp_category",
                        # 2025 AHA/ACC categories; the worse of the two numbers decides.
                        "categories": [
                            {"label": "normal", "systolic_below": 120, "diastolic_below": 80, "score": 100},
                            {"label": "elevated", "systolic_below": 130, "diastolic_below": 80, "score": 75},
                            {"label": "stage 1", "systolic_below": 140, "diastolic_below": 90, "score": 45},
                            {"label": "stage 2", "systolic_below": None, "diastolic_below": None, "score": 15},
                        ],
                    },
                    "reference": "2025 AHA/ACC blood pressure categories",
                },
                {
                    "key": "spo2",
                    "label": "Blood oxygen",
                    "metric": "spo2",
                    "agg": "mean",
                    "window_days": 7,
                    "half_life_days": 3,
                    "weight": 0.2,
                    "score": {"type": "piecewise", "points": [[90, 10], [92, 40], [95, 100]]},
                    "reference": "Normal pulse oximetry 95-100 %",
                },
            ],
        },
        {
            "key": "recovery",
            "label": "Recovery",
            "weight": 15,
            "inputs": [
                {
                    "key": "hrv",
                    "label": "HRV (SDNN) against your own 60-day baseline",
                    "metric": "hrv_sdnn",
                    "agg": "mean",
                    "window_days": 7,
                    "half_life_days": 3,
                    "weight": 0.6,
                    "score": {
                        "type": "ratio_to_baseline",
                        "baseline_days": 60,
                        "min_baseline_points": 14,
                        # Direction only: above your own baseline is better.
                        "points": [[0.8, 20], [0.9, 35], [1.0, 60], [1.1, 85], [1.2, 100]],
                    },
                    "reference": "Direction against own baseline (no population cut-off)",
                },
                {
                    "key": "sleep",
                    "label": "Night in bed (house sensors, 7-day average)",
                    # From the house, not a watch: last activity outside the bedroom at night to
                    # the first in the morning (importer.derived.night). Time in bed, so awake time
                    # in bed counts too; nights away from home are unknown, not short.
                    "metric": "in_bed_hours",
                    "agg": "mean",
                    "window_days": 7,
                    "half_life_days": 3,
                    "weight": 0.4,
                    "score": {
                        "type": "piecewise",
                        # 7 h asleep at 85 % sleep efficiency is about 8.2 h in bed.
                        "points": [[5, 0], [6, 25], [7, 55], [8.2, 100], [10.5, 100], [12, 70]],
                    },
                    "reference": "AASM/SRS: 7 or more hours asleep; sleep efficiency 85 % or more (Ohayon et al. 2017)",
                },
            ],
        },
        {
            "key": "activity_strength",
            "label": "Activity and strength",
            "weight": 15,
            "inputs": [
                {
                    "key": "exercise_minutes",
                    "label": "Exercise minutes (7 days)",
                    "metric": "exercise_min",
                    "agg": "sum",
                    "window_days": 7,
                    "half_life_days": 3,
                    "weight": 0.4,
                    "score": {"type": "piecewise", "points": [[0, 0], [150, 100]]},
                    "reference": "WHO: 150 minutes of moderate activity a week",
                },
                {
                    "key": "strength_sessions",
                    "label": "Strength sessions (7 days)",
                    "metric": "strength_sessions",
                    "agg": "sum",
                    "window_days": 7,
                    "half_life_days": 7,
                    "weight": 0.3,
                    "score": {"type": "piecewise", "points": [[0, 0], [2, 100]]},
                    "reference": "WHO: muscle-strengthening on 2 or more days a week",
                },
                {
                    "key": "steps",
                    "label": "Steps (7-day average)",
                    "metric": "steps",
                    "agg": "mean",
                    "window_days": 7,
                    "half_life_days": 3,
                    "weight": 0.3,
                    "score": {
                        "type": "piecewise",
                        "points": [[2000, 0], [4000, 25], [7000, 60], [8000, 80], [10000, 100]],
                    },
                    "reference": "Paluch et al., Lancet Public Health 2022: benefit levels off at 8,000-10,000 steps",
                },
            ],
        },
    ],
}

MENTAL = {
    "key": "mental",
    "label": "Mental",
    "components": [
        {
            "key": "self_report",
            "label": "How you say you feel",
            "weight": 40,
            "inputs": [
                {
                    "key": "mood",
                    "label": "Mood (State of Mind, 7-day average)",
                    "metric": "mood_valence",
                    "agg": "mean",
                    "window_days": 7,
                    "half_life_days": 3,
                    "weight": 0.6,
                    # Apple's valence -1..+1 -> 0..100.
                    "score": {"type": "piecewise", "points": [[-1, 0], [1, 100]]},
                    "reference": "Apple State of Mind valence (-1 very unpleasant, +1 very pleasant)",
                },
                {
                    "key": "who5",
                    "label": "WHO-5 Well-Being Index",
                    "metric": "who5",
                    "agg": "latest",
                    "half_life_days": 14,
                    "weight": 0.4,
                    "score": {"type": "piecewise", "points": [[0, 0], [100, 100]]},
                    "reference": "WHO-5 (0-100; below 50 suggests low wellbeing)",
                },
            ],
        },
        {
            "key": "connection",
            "label": "Connection",
            "weight": 20,
            "ai_input": {
                "key": "ai_connection",
                "label": "AI rating against the Connection rubric",
                "metric": "ai:connection",
                "agg": "latest",
                "half_life_days": 3,
                "max_age_days": 7,
            },
            # Used only when there is no recent AI rating. Texting alone tops out at 50, the
            # rubric's "regular texting" anchor; in-person time needs the AI's reading.
            "inputs": [
                {
                    "key": "message_people",
                    "label": "People messaged per day (7-day average)",
                    "metric": "msg_people",
                    "agg": "mean",
                    "window_days": 7,
                    "half_life_days": 3,
                    "weight": 0.5,
                    "score": {"type": "piecewise", "points": [[0, 0], [1, 30], [3, 60], [6, 80], [10, 100]]},
                    "reference": "Design anchor (rubric: regular texting = 50 overall)",
                },
                {
                    "key": "two_way",
                    "label": "Two-way conversations per day (7-day average)",
                    "metric": "msg_two_way",
                    "agg": "mean",
                    "window_days": 7,
                    "half_life_days": 3,
                    "weight": 0.3,
                    "score": {"type": "piecewise", "points": [[0, 0], [1, 40], [3, 80], [5, 100]]},
                    "reference": "Design anchor",
                },
                {
                    "key": "places",
                    "label": "Hours at friends' and family's places (7 days)",
                    "metric": "named_place_hours",
                    "agg": "sum",
                    "window_days": 7,
                    "half_life_days": 3,
                    "weight": 0.2,
                    "score": {"type": "piecewise", "points": [[0, 0], [2, 40], [6, 80], [12, 100]]},
                    "reference": "Design anchor",
                },
            ],
            "formula_cap": 50,
        },
        {
            "key": "outdoors",
            "label": "Outdoors and movement",
            "weight": 12,
            "inputs": [
                {
                    "key": "time_outside",
                    "label": "Time outside (7-day average, against the season)",
                    # The largest of: the Watch's time in daylight (0 when worn and none), outdoor
                    # workouts, walking while away (not at work or a named place) and moving
                    # about at home while the indoor sensors are quiet (importer.derived).
                    "metric": "outside_min",
                    "agg": "mean",
                    "window_days": 7,
                    "half_life_days": 3,
                    "weight": 0.6,
                    "score": {"type": "seasonal_target", "targets_by_month": OUTSIDE_TARGET_BY_MONTH},
                    "reference": "Design anchor by month",
                },
                {
                    "key": "outings",
                    "label": "Hours out, not at work (7-day average)",
                    "metric": "outing_hours",
                    "agg": "mean",
                    "window_days": 7,
                    "half_life_days": 3,
                    "weight": 0.2,
                    "score": {"type": "piecewise", "points": [[0, 0], [0.5, 40], [1.5, 80], [3, 100]]},
                    "reference": "Design anchor",
                },
                {
                    "key": "steps_outdoors",
                    "label": "Steps (7-day average)",
                    "metric": "steps",
                    "agg": "mean",
                    "window_days": 7,
                    "half_life_days": 3,
                    "weight": 0.2,
                    "score": {
                        "type": "piecewise",
                        "points": [[2000, 0], [4000, 25], [7000, 60], [8000, 80], [10000, 100]],
                    },
                    "reference": "Paluch et al. 2022 (as in Activity)",
                },
            ],
        },
        {
            "key": "home",
            "label": "Home",
            "weight": 12,
            "inputs": [
                {
                    "key": "tidiness",
                    "label": "Room tidiness (the messier half of the rooms, daily camera pass)",
                    # The importer stores the mean of the lower half of the room ratings (4 rooms:
                    # the two lowest), so a tidy room can't offset a messy one.
                    "metric": "ai:home",
                    "agg": "mean",
                    "window_days": 3,
                    "half_life_days": 3,
                    "weight": 0.7,
                    "score": {"type": "piecewise", "points": [[0, 0], [100, 100]]},
                    "reference": "AI rating 0-100 against the chore tracker's rubric (home-v2)",
                },
                # The chore backlog, not this week's flow: how many chores the camera pass has open
                # (each one a real mess, one per pile or surface) and how long they have waited.
                {
                    "key": "open_chores",
                    "label": "Open camera chores",
                    "metric": "chores_open",
                    "agg": "latest",
                    "half_life_days": 3,
                    "weight": 0.15,
                    "score": {
                        "type": "piecewise",
                        # 0 = nothing the cameras flag; 1 = one real mess left out; 6 = the most the
                        # tracker has had open at once.
                        "points": [[0, 100], [1, 60], [2, 35], [3, 20], [4, 10], [6, 0]],
                    },
                    "reference": "Design anchor from the chore tracker's own history",
                },
                {
                    "key": "chore_days",
                    "label": "Days the open camera chores have waited (total)",
                    # Each open chore's age since the cameras first saw it, added up: one chore left
                    # a week = 7, three chores left about six weeks = 100 or more.
                    "metric": "chores_waiting_days",
                    "agg": "latest",
                    "half_life_days": 3,
                    "weight": 0.15,
                    "score": {
                        "type": "piecewise",
                        # Done by the next day's pass = 1-3; a week = 60; two weeks = 40; a month = 15.
                        "points": [[0, 100], [3, 80], [7, 60], [14, 40], [30, 15], [60, 0]],
                    },
                    "reference": "Design anchor from the chore tracker's own history",
                },
                {
                    "key": "chores",
                    "label": "Tasks done vs added (7 days)",
                    # Off: it counts every personal to-do, not the house.
                    "metric": "tasks_completed",
                    "metric_2": "tasks_created",
                    "agg": "ratio_sum",
                    # A week with nothing added and nothing done is kept up, not missing.
                    "zero_over_zero": 1.0,
                    "window_days": 7,
                    "half_life_days": 3,
                    "weight": 0,
                    "score": {"type": "piecewise", "points": [[0, 20], [0.5, 60], [1, 100]]},
                    "reference": "Design anchor: keeping up = done at least as many as added",
                },
            ],
        },
        {
            "key": "rhythm",
            "label": "Rhythm",
            "weight": 8,
            "inputs": [
                {
                    "key": "wake_regularity",
                    "label": "Regular wake time (spread over 14 days)",
                    # The house's wake time; Apple's first steps after 04:00 where the house has none.
                    "metric": "wake_min",
                    "agg": "std",
                    "window_days": 14,
                    "min_points": 5,
                    "half_life_days": 3,
                    "weight": 0.5,
                    "score": {"type": "piecewise", "points": [[30, 100], [60, 70], [90, 40], [150, 10]]},
                    "reference": "Design anchor (standard deviation in minutes)",
                },
                {
                    "key": "bedtime_regularity",
                    "label": "Regular bedtime (spread over 14 days)",
                    "metric": "bedtime_min",
                    "agg": "std",
                    "window_days": 14,
                    "min_points": 5,
                    "half_life_days": 3,
                    "weight": 0.2,
                    "score": {"type": "piecewise", "points": [[30, 100], [60, 70], [90, 40], [150, 10]]},
                    "reference": "Design anchor (standard deviation in minutes)",
                },
                {
                    "key": "late_screen",
                    "label": "Late-night screen time on the Macs (after 11 PM, 7-day average)",
                    # Off: Timing sees only the Macs, not the phone, so it reads 0 almost every night.
                    "metric": "late_screen_min",
                    "agg": "mean",
                    "window_days": 7,
                    "half_life_days": 3,
                    "weight": 0,
                    "score": {"type": "piecewise", "points": [[0, 100], [30, 70], [60, 40], [120, 10]]},
                    "reference": "Design anchor",
                },
                {
                    "key": "sleep_rhythm",
                    "label": "Night in bed (house sensors)",
                    "metric": "in_bed_hours",
                    "agg": "mean",
                    "window_days": 7,
                    "half_life_days": 3,
                    "weight": 0.3,
                    "score": {"type": "piecewise", "points": [[6, 25], [7, 55], [8.2, 100], [10.5, 100], [12, 70]]},
                    "reference": "AASM/SRS: 7 or more hours asleep (as in Recovery)",
                },
            ],
        },
        {
            "key": "engagement",
            "label": "Engagement and tone",
            "weight": 8,
            "ai_input": {
                "key": "ai_engagement",
                "label": "AI rating against the Engagement rubric",
                "metric": "ai:engagement",
                "agg": "latest",
                "half_life_days": 3,
                "max_age_days": 7,
            },
            "inputs": [],
        },
    ],
}

RUBRICS = {
    "connection": (
        "Rate contact with friends and family outside work over the last 7 days, 0-100. "
        "0 = no contact outside work for a week; 50 = regular texting and about one in-person "
        "plan a week; 100 = several in-person plans with friends or family a week. "
        "Evidence: counts and kinds of contact only, never names or quotes."
    ),
    "home": (
        "Rate how tidy each room looks in today's camera pass, 0-100 (clutter, dishes, "
        "laundry, surfaces). 100 = clean and put away; 50 = lived-in, a few things out; 0 = piled "
        "up. The worst category decides; full laundry baskets are piles and a covered desk is a "
        "covered surface. The house is the mean of the messier half of the rooms. "
        "Store the numbers only; never keep images."
    ),
    "engagement": (
        "Rate engagement and tone of the day, 0-100: projects, hobbies, making things, "
        "learning, and the tone of the diary. 0 = flat, nothing taken up; 50 = an ordinary day "
        "with some interest; 100 = absorbed in something chosen, upbeat tone. "
        "Evidence: activity kinds only, never names or quotes."
    ),
}

DEFAULT_CONFIG = {
    "schema": 1,
    "floor": DEFAULT_FLOOR,
    "freshness_grace_days": FRESHNESS_GRACE_DAYS,
    "ai_adjust_limit": 5,
    "scores": [PHYSICAL, MENTAL],
    "rubrics": RUBRICS,
    "rubric_version": "2026-12-17",
}


def default_config() -> dict:
    """A fresh deep copy of the default config (callers may modify it)."""
    return copy.deepcopy(DEFAULT_CONFIG)
