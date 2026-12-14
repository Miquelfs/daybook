"""The 2027 plan as data the code reads (TRAINING_PLAN.md §4–6). D5 moves it into plan_quarters /
plan_weeks; until then these constants are the single place it lives."""

from __future__ import annotations

from datetime import date

PLAN_START = "2026-12-15"   # the first day of the plan (rules apply from here)

# (date, rapid rating) — the stepped target line
MILESTONES = [
    ("2026-12-14", 1010),
    ("2027-03-31", 1200),
    ("2027-06-30", 1400),
    ("2027-09-30", 1600),
    ("2027-12-31", 2000),
]

# Checkpoints (TRAINING_PLAN §6): date → targets. clock = minutes left at the end of losses (upper bound);
# punish = share of opponent blunders punished.
CHECKPOINTS = [
    {"date": "2026-12-14", "rating": 1010, "blunders": 3.3, "clock": 6.0, "punish": 0.61},
    {"date": "2027-03-31", "rating": 1200, "blunders": 2.5, "clock": 3.0, "punish": 0.65},
    {"date": "2027-06-30", "rating": 1400, "blunders": 2.0, "clock": 3.0, "punish": 0.75},
    {"date": "2027-09-30", "rating": 1600, "blunders": 1.5, "clock": 2.0, "punish": 0.80},
    {"date": "2027-12-31", "rating": 2000, "blunders": 1.0, "clock": 2.0, "punish": 0.85},
]


def next_checkpoint(today: date) -> dict:
    return next((c for c in CHECKPOINTS if date.fromisoformat(c["date"]) > today), CHECKPOINTS[-1])


# Games a day (TRAINING_PLAN §4): Mon–Fri 1, Saturday 2, Sunday none (endgames, report, own blunders).
DAILY_GAMES = {0: 1, 1: 1, 2: 1, 3: 1, 4: 1, 5: 2, 6: 0}
STOP_AFTER_LOSSES = 2       # two losses in a row → done for the day
MAX_GAMES_A_DAY = 3         # more than this in one day breaks the composure streak

# Q1 tactics themes, two weeks each from Monday 4 Jan 2027, then a mix (TRAINING_PLAN §5).
Q1_START = date(2027, 1, 4)
Q1_THEMES = ["hangingPiece", "mateIn1", "fork", "pin", "mateIn2", "trappedPiece"]
THEME_LABEL = {
    "hangingPiece": "Hanging piece", "mateIn1": "Mate in 1", "fork": "Fork", "pin": "Pin",
    "mateIn2": "Mate in 2", "trappedPiece": "Trapped piece", "mix": "Mix",
}


def next_milestone(today: date) -> dict | None:
    for d, r in MILESTONES:
        if date.fromisoformat(d) > today:
            return {"date": d, "rating": r}
    return None


def theme_of_week(today: date) -> dict:
    """The Lichess theme to train this week, with its link."""
    if today < Q1_START:
        key = Q1_THEMES[0]
    else:
        i = (today - Q1_START).days // 14
        key = Q1_THEMES[i] if i < len(Q1_THEMES) else "mix"
    url = "https://lichess.org/training" + ("" if key == "mix" else f"/{key}")
    return {"key": key, "label": THEME_LABEL.get(key, key), "url": url}
