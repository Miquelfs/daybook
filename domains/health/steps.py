"""
Steps over every horizon: this week / month / year against the one before, the last 52 weeks and
24 months, each year side by side, and the best day / week / month.

Only finished days count (today is still filling up) and a day with no reading is left out rather
than counted as zero — a watch left on the charger isn't a sedentary day.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

GOAL = 10_000
STEP_M = 0.75          # a step ≈ 0.75 m, for the "≈ km walked" line


def _days(conn: sqlite3.Connection, end: date) -> dict[str, int]:
    return {r[0]: r[1] for r in conn.execute(
        "SELECT date, steps FROM daily_stats WHERE steps > 0 AND date < ? ORDER BY date", (end.isoformat(),))}


def _agg(vals: list[int]) -> dict | None:
    if not vals:
        return None
    return {"avg": round(sum(vals) / len(vals)), "total": sum(vals), "days": len(vals),
            "goal_days": sum(1 for v in vals if v >= GOAL)}


def _between(days: dict[str, int], a: date, b: date) -> list[int]:
    s, e = a.isoformat(), b.isoformat()
    return [v for d, v in days.items() if s <= d <= e]


def _month_start(d: date, back: int = 0) -> date:
    y, m = d.year, d.month - back
    y, m = y + (m - 1) // 12, (m - 1) % 12 + 1
    return date(y, m, 1)


def _month_end(first: date) -> date:
    return _month_start(first, -1) - timedelta(days=1)


def _year_ago(d: date) -> date:
    try:
        return d.replace(year=d.year - 1)
    except ValueError:                               # 29 Feb
        return d.replace(year=d.year - 1, day=28)


def report(conn: sqlite3.Connection, today: date | None = None) -> dict:
    today = today or date.today()
    y = today - timedelta(days=1)                    # the last finished day
    days = _days(conn, today)
    if not days:
        return {"goal": GOAL, "periods": [], "weeks": [], "months": [], "years": []}

    wk = today - timedelta(days=today.weekday())     # Monday
    mo = today.replace(day=1)
    yr = date(today.year, 1, 1)
    # Each period against the same stretch before it (this week so far vs last week up to the same weekday).
    span = (today - wk).days
    pairs = [
        ("week", "This week", wk, y, wk - timedelta(days=7), wk - timedelta(days=7) + timedelta(days=max(span - 1, 0))),
        ("month", "This month", mo, y, _month_start(today, 1), _month_start(today, 1) + timedelta(days=max(today.day - 2, 0))),
        ("year", "This year", yr, y, date(today.year - 1, 1, 1), _year_ago(y)),
        ("last_365", "Last 365 days", today - timedelta(days=365), y, today - timedelta(days=730), today - timedelta(days=366)),
    ]
    periods = []
    for key, label, a, b, pa, pb in pairs:
        cur = _agg(_between(days, a, b)) if a <= b else None
        prev = _agg(_between(days, pa, pb))
        periods.append({"key": key, "label": label, "start": a.isoformat(), "end": b.isoformat(),
                        **(cur or {"avg": None, "total": 0, "days": 0, "goal_days": 0}),
                        "prev_avg": prev["avg"] if prev else None})

    weeks = []
    for i in range(51, -1, -1):
        a = wk - timedelta(days=7 * i)
        v = _between(days, a, min(a + timedelta(days=6), y))
        weeks.append({"start": a.isoformat(), "avg": round(sum(v) / len(v)) if v else None, "days": len(v)})

    months = []
    for i in range(23, -1, -1):
        a = _month_start(today, i)
        v = _between(days, a, min(_month_end(a), y))
        months.append({"month": a.isoformat()[:7], "avg": round(sum(v) / len(v)) if v else None, "days": len(v)})

    years = []
    for yy in range(int(min(days)[:4]), today.year + 1):
        v = _between(days, date(yy, 1, 1), min(date(yy, 12, 31), y))
        if not v:
            continue
        best = max(((d, s) for d, s in days.items() if d.startswith(str(yy))), key=lambda x: x[1])
        years.append({"year": yy, **_agg(v), "km": round(sum(v) * STEP_M / 1000),
                      "best_day": {"date": best[0], "steps": best[1]}, "partial": yy == today.year})

    best_day = max(days.items(), key=lambda x: x[1])
    full_weeks = [w for w in weeks if w["days"] >= 6 and w["avg"]]
    full_months = [m for m in months if m["days"] >= 25 and m["avg"]]

    # Days in a row at the goal, ending on the last finished day (and the longest ever).
    run = longest = 0
    prev_d = None
    for d, v in days.items():
        dd = date.fromisoformat(d)
        if v < GOAL:
            run = 0
        else:
            run = run + 1 if run and prev_d and (dd - prev_d).days == 1 else 1
        longest = max(longest, run)
        prev_d = dd
    current = run if days.get(y.isoformat(), 0) >= GOAL else 0

    return {
        "goal": GOAL,
        "periods": periods,
        "weeks": weeks,
        "months": months,
        "years": years,
        "best": {
            "day": {"date": best_day[0], "steps": best_day[1]},
            "week": max(full_weeks, key=lambda w: w["avg"]) if full_weeks else None,
            "month": max(full_months, key=lambda m: m["avg"]) if full_months else None,
        },
        "streak": {"current": current, "longest": longest},
    }
