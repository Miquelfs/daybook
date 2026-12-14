"""The numbers the /chess page shows — all from the games alone (no engine before D2).

  rating        — current rapid (today's chess.com snapshot, else the last rapid game) vs the next milestone
  chains        — how you score as the first game of a session vs straight after 1 / 2+ losses, and
                  what long sessions cost in rating: the "one more game" habit, measured
  composure     — days in a row without a chain (no game started straight after 2 losses in a row, and
                  no more than MAX_GAMES_A_DAY games); days without chess count as clean
  clock         — median clock left at the end of your rated 10|0 losses (the plan's 6 → 1–3 min)
  minutes       — time spent playing (game durations), for the screen-time swap
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from pathlib import Path
from statistics import median

from domains.chess.db import DAYBOOK_PATH
from domains.chess.plan import MAX_GAMES_A_DAY, MILESTONES, PLAN_START, next_milestone, theme_of_week

LIVE = "time_class != 'daily' AND duration_s IS NOT NULL"
TEN = "time_control = '600' AND rules = 'chess' AND rated = 1"


def current_account(con: sqlite3.Connection) -> str:
    r = con.execute("SELECT username FROM accounts WHERE is_current = 1 LIMIT 1").fetchone()
    return r[0] if r else "miqf"


def score(rows) -> float | None:
    rows = list(rows)
    if not rows:
        return None
    return round(sum(1 if r["result"] == "win" else 0.5 if r["result"] == "draw" else 0 for r in rows) / len(rows), 3)


def rating(con: sqlite3.Connection, today: date) -> dict:
    acc = current_account(con)
    snap = con.execute("SELECT date, rapid, rapid_best FROM rating_snapshots WHERE rapid IS NOT NULL "
                       "ORDER BY date DESC LIMIT 1").fetchone()
    last = con.execute("SELECT my_rating, local_date FROM games WHERE account=? AND rated=1 AND time_class='rapid' "
                       "ORDER BY end_time DESC LIMIT 1", (acc,)).fetchone()
    now = snap["rapid"] if snap else (last["my_rating"] if last else None)
    week_ago = con.execute("SELECT my_rating FROM games WHERE account=? AND rated=1 AND time_class='rapid' "
                           "AND local_date <= ? ORDER BY end_time DESC LIMIT 1",
                           (acc, (today - timedelta(days=7)).isoformat())).fetchone()
    return {
        "rapid": now,
        "best": snap["rapid_best"] if snap else None,
        "as_of": snap["date"] if snap else (last["local_date"] if last else None),
        "delta_7d": (now - week_ago["my_rating"]) if now is not None and week_ago else None,
        "next": next_milestone(today),
        "start": MILESTONES[0][1],
    }


def rating_series(con: sqlite3.Connection, since: str) -> list[dict]:
    """One point a day: your rapid rating after the day's last rated rapid game."""
    rows = con.execute(
        "SELECT local_date AS date, my_rating AS rating FROM games g WHERE account=? AND rated=1 "
        "AND time_class='rapid' AND local_date >= ? AND end_time = (SELECT MAX(end_time) FROM games h "
        "WHERE h.account=g.account AND h.rated=1 AND h.time_class='rapid' AND h.local_date=g.local_date) "
        "ORDER BY local_date", (current_account(con), since)).fetchall()
    return [dict(r) for r in rows]


def _deltas(con: sqlite3.Connection, acc: str) -> dict[str, int]:
    """url → rating change of that game (vs the previous rated game of the same time class)."""
    out, prev = {}, {}
    for r in con.execute("SELECT url, time_class, my_rating FROM games WHERE account=? AND rated=1 "
                         "AND my_rating IS NOT NULL ORDER BY end_time", (acc,)):
        p = prev.get(r["time_class"])
        if p is not None:
            out[r["url"]] = r["my_rating"] - p
        prev[r["time_class"]] = r["my_rating"]
    return out


def chains(con: sqlite3.Connection, last_n: int = 1000) -> dict:
    """Over your last `last_n` rated live games (a window by count: some years you barely played)."""
    acc = current_account(con)
    games = con.execute(f"SELECT * FROM (SELECT url, result, session_start, session_pos, loss_streak, start_utc, "
                        f"local_date FROM games WHERE account=? AND rated=1 AND {LIVE} AND session_pos IS NOT NULL "
                        f"ORDER BY start_utc DESC LIMIT ?) ORDER BY start_utc", (acc, last_n)).fetchall()
    since = games[0]["local_date"] if games else None
    groups = {
        "first": [g for g in games if g["session_pos"] == 1],
        "after_win": [g for g in games if g["session_pos"] > 1 and g["loss_streak"] == 0],
        "after_1_loss": [g for g in games if g["session_pos"] > 1 and g["loss_streak"] == 1],
        "after_2_losses": [g for g in games if g["session_pos"] > 1 and g["loss_streak"] >= 2],
    }
    deltas = _deltas(con, acc)
    by_session: dict[str, list] = {}
    for g in games:
        by_session.setdefault(g["session_start"], []).append(g)
    long_ = [s for s in by_session.values() if len(s) >= 4]
    short = [s for s in by_session.values() if len(s) <= 2]

    def avg_change(sessions):
        vals = [sum(deltas.get(g["url"], 0) for g in s) for s in sessions]
        return round(sum(vals) / len(vals), 1) if vals else None

    return {
        "since": since,
        "rows": [{"key": k, "games": len(v), "score": score(v)} for k, v in groups.items()],
        "sessions": len(by_session),
        "long_sessions": len(long_),
        "long_session_change": avg_change(long_),
        "short_session_change": avg_change(short),
        "longest": max((len(s) for s in by_session.values()), default=0),
    }


def break_days(con: sqlite3.Connection) -> dict[str, str]:
    """local_date → why that day broke composure."""
    acc = current_account(con)
    out: dict[str, str] = {}
    for r in con.execute(f"SELECT local_date, COUNT(*) n, MAX(loss_streak) ls FROM games WHERE account=? AND {LIVE} "
                         f"GROUP BY local_date", (acc,)):
        if (r["ls"] or 0) >= 2:
            out[r["local_date"]] = "played on after 2 losses in a row"
        elif r["n"] > MAX_GAMES_A_DAY:
            out[r["local_date"]] = f"{r['n']} games in one day"
    return out


def composure(con: sqlite3.Connection, today: date, since: str = PLAN_START) -> dict:
    """Current and best run of days without a chain, counted from `since` (the plan's first day)."""
    breaks = break_days(con)
    start = date.fromisoformat(since)
    if today < start:
        return {"current": 0, "best": 0, "last_break": None, "why": None, "since": since}
    run = best = 0
    d = start
    while d <= today:
        run = 0 if d.isoformat() in breaks else run + 1
        best = max(best, run)
        d += timedelta(days=1)
    last = max((k for k in breaks if k >= since), default=None)
    return {"current": run, "best": best, "last_break": last, "why": breaks.get(last) if last else None,
            "since": since}


def clock_in_losses(con: sqlite3.Connection, last_n: int = 30) -> dict:
    rows = con.execute(f"SELECT my_clock_end FROM games WHERE account=? AND {TEN} AND result='loss' "
                       f"AND my_clock_end IS NOT NULL ORDER BY end_time DESC LIMIT ?",
                       (current_account(con), last_n)).fetchall()
    vals = [r[0] for r in rows]
    return {"median_s": round(median(vals)) if vals else None, "games": len(vals)}


def minutes_by_day(con: sqlite3.Connection, start: str, end: str) -> dict[str, int]:
    return {r[0]: round(r[1] / 60) for r in con.execute(
        f"SELECT local_date, SUM(duration_s) FROM games WHERE {LIVE} AND local_date BETWEEN ? AND ? "
        f"GROUP BY local_date", (start, end))}


def screen_swap(con: sqlite3.Connection, today: date, daybook: Path | str | None = DAYBOOK_PATH) -> dict | None:
    """Distracting phone minutes a day, last 7 days vs the 30 days before the plan — next to chess minutes."""
    if daybook is None or not Path(daybook).exists() or Path(daybook).stat().st_size == 0:
        return None
    week = ((today - timedelta(days=7)).isoformat(), (today - timedelta(days=1)).isoformat())
    base_end = date.fromisoformat(PLAN_START) - timedelta(days=1)
    base = ((base_end - timedelta(days=29)).isoformat(), base_end.isoformat())
    try:
        dc = sqlite3.connect(f"file:{daybook}?mode=ro", uri=True, timeout=10)
        try:
            q = ("SELECT AVG(distracting_minutes), COUNT(*) FROM screen_time WHERE date BETWEEN ? AND ? "
                 "AND distracting_minutes IS NOT NULL")
            now_avg, now_n = dc.execute(q, week).fetchone()
            base_avg, base_n = dc.execute(q, base).fetchone()
        finally:
            dc.close()
    except sqlite3.Error:
        return None
    chess = minutes_by_day(con, *week)
    return {
        "distracting_now": round(now_avg) if now_avg is not None else None, "days_now": now_n,
        "distracting_before": round(base_avg) if base_avg is not None else None, "days_before": base_n,
        "chess_per_day": round(sum(chess.values()) / 7),
    }


def game_row(r: sqlite3.Row) -> dict:
    keys = ["url", "local_date", "start_utc", "time_class", "time_control", "rated", "my_color", "my_rating",
            "opp_rating", "opp_name", "result", "how", "opening", "n_moves", "my_clock_end", "duration_s",
            "session_pos", "loss_streak"]
    return {k: r[k] for k in keys}


def recent_games(con: sqlite3.Connection, limit: int = 30, offset: int = 0, ten_only: bool = False) -> list[dict]:
    where = f"WHERE account = ? {'AND ' + TEN if ten_only else ''}"
    rows = con.execute(f"SELECT * FROM games {where} ORDER BY end_time DESC LIMIT ? OFFSET ?",
                       (current_account(con), limit, offset)).fetchall()
    return [game_row(r) for r in rows]


def summary(con: sqlite3.Connection, today: date | None = None, daybook=DAYBOOK_PATH) -> dict:
    today = today or date.today()
    acc = current_account(con)
    d30 = (today - timedelta(days=30)).isoformat()
    ten30 = con.execute(f"SELECT result FROM games WHERE account=? AND {TEN} AND local_date >= ?", (acc, d30)).fetchall()
    week_start = today - timedelta(days=today.weekday())
    week_min = sum(minutes_by_day(con, week_start.isoformat(), today.isoformat()).values())
    fast = con.execute("SELECT COUNT(*) FROM games WHERE account=? AND rated=1 AND time_class IN ('blitz','bullet') "
                       "AND local_date >= ?", (acc, week_start.isoformat())).fetchone()[0]
    counts = con.execute(f"SELECT COUNT(*), SUM({TEN}) FROM games").fetchone()
    return {
        "account": acc,
        "rating": rating(con, today),
        "series": rating_series(con, (today - timedelta(days=730)).isoformat()),
        "milestones": [{"date": d, "rating": r} for d, r in MILESTONES],
        "ten_30d": {"games": len(ten30), "score": score(ten30)},
        "clock_in_losses": clock_in_losses(con),
        "minutes_this_week": week_min,
        "fast_games_this_week": fast,
        "chains": chains(con),
        "composure": composure(con, today),
        "screen_swap": screen_swap(con, today, daybook),
        "theme": theme_of_week(today),
        "games_total": counts[0],
        "games_ten": counts[1] or 0,
        "recent": recent_games(con, 12),
    }
