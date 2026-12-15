"""The day's chess checklist (D5): what "The daily hour" asks for today, ticked by the data itself.

  Mon–Fri   Lichess puzzles on the theme of the week (LICHESS_TARGET) · my puzzles due · 1 game · a line on each loss
  Saturday  my puzzles · 2 games · a line on each loss                    (no tactics: TRAINING_PLAN §4)
  Sunday    my puzzles · endgame drill (by hand) · a look at the week (by hand)

Games and lessons come from chess.com + `reviews`, Lichess from the hourly sync, my puzzles from the
queue — nothing is typed except Sunday's two ticks (`chess_ticks`). A day counts when every item is
done; the training streak runs from the plan's first day. My puzzles can't be judged afterwards (the
queue moves on), so each read of today stores what was left in `daily_log.puzzles_left`.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime, timedelta, timezone

from domains.chess.plan import DAILY_GAMES, PLAN_START, theme_of_week
from domains.chess.summary import LIVE, current_account

LICHESS_TARGET = 15            # puzzles ≈ 25 minutes, accuracy over speed
LICHESS_GAP_S = 180            # time between two puzzles counted as solving, at most
MANUAL = {"endgame", "week"}
PRACTICE_URL = "https://lichess.org/practice"


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def lichess_day(con: sqlite3.Connection, d: str, theme_key: str) -> dict:
    rows = con.execute("SELECT date, themes, win FROM lichess_puzzle_activity WHERE local_date=? ORDER BY date",
                       (d,)).fetchall()
    times = [datetime.strptime(r["date"], "%Y-%m-%dT%H:%M:%SZ").timestamp() for r in rows]
    secs = (60 if times else 0) + sum(min(b - a, LICHESS_GAP_S) for a, b in zip(times, times[1:]))
    on_theme = sum(1 for r in rows if theme_key in json.loads(r["themes"] or "[]"))
    return {"n": len(rows), "won": sum(r["win"] or 0 for r in rows), "on_theme": on_theme,
            "minutes": round(secs / 60), "target": LICHESS_TARGET, "done": len(rows) >= LICHESS_TARGET}


def connected(con: sqlite3.Connection) -> bool:
    from domains.chess.sources.lichess import token
    return bool(token()) or con.execute("SELECT 1 FROM lichess_puzzle_activity LIMIT 1").fetchone() is not None


def _games(con: sqlite3.Connection, d: str) -> list[sqlite3.Row]:
    return con.execute(f"SELECT g.url, g.result, g.opp_name, g.time_class, r.lesson FROM games g "
                       f"LEFT JOIN reviews r ON r.url = g.url WHERE g.account=? AND g.local_date=? AND {LIVE} "
                       f"ORDER BY g.start_utc", (current_account(con), d)).fetchall()


def _own_puzzles(con: sqlite3.Connection, d: date, today: date) -> dict:
    ds = d.isoformat()
    reviewed = con.execute("SELECT COUNT(*) FROM puzzle_reviews WHERE substr(reviewed_at, 1, 10) = ?",
                           (ds,)).fetchone()[0]
    if d == today:
        from domains.chess.puzzles.schedule import left_today
        left = left_today(con, today)
    else:
        row = con.execute("SELECT puzzles_left FROM daily_log WHERE date=?", (ds,)).fetchone()
        if row and row["puzzles_left"] is not None:
            left = row["puzzles_left"]
        else:   # never seen that day: done if you did some, or there were none yet
            existed = con.execute("SELECT 1 FROM puzzles WHERE substr(created_at, 1, 10) <= ? LIMIT 1",
                                  (ds,)).fetchone()
            left = 0 if reviewed or not existed else 1
    return {"reviewed": reviewed, "left": left, "done": left == 0}


def day(con: sqlite3.Connection, d: date, today: date | None = None) -> dict:
    """Every item of day `d` with whether it's done."""
    today = today or date.today()
    ds, wd = d.isoformat(), d.weekday()
    theme = theme_of_week(d)
    ticks = {r["item"] for r in con.execute("SELECT item FROM chess_ticks WHERE local_date=?", (ds,))}
    items: list[dict] = []

    if wd < 5 and connected(con):
        lz = lichess_day(con, ds, theme["key"])
        detail = f"{lz['n']} of {lz['target']}"
        if lz["n"]:
            detail += f" · {lz['on_theme']} on the theme · ~{lz['minutes']} min"
        items.append({"key": "lichess", "label": f"Lichess puzzles · {theme['label']}", "done": lz["done"],
                      "detail": detail, "href": theme["url"], "external": True})

    own = _own_puzzles(con, d, today)
    items.append({"key": "puzzles", "label": "Your puzzles", "done": own["done"],
                  "detail": (f"{own['reviewed']} done" if own["done"] else f"{own['left']} left"
                             + (f" · {own['reviewed']} done" if own["reviewed"] else "")),
                  "href": "/chess/puzzles"})

    budget = DAILY_GAMES[wd]
    games = _games(con, ds)
    if budget:
        n = len(games)
        items.append({"key": "games", "label": f"{budget} game{'s' if budget > 1 else ''} of 10|0",
                      "done": n >= budget,
                      "detail": f"{n} of {budget}" + (" · over" if n > budget else ""),
                      "over": n > budget,
                      "href": f"/chess/games/{games[-1]['url'].rstrip('/').rsplit('/', 1)[-1]}" if games else "/chess/gate"})
        losses = [g for g in games if g["result"] == "loss"]
        missing = [{"url": g["url"], "opp_name": g["opp_name"]} for g in losses if not g["lesson"]]
        items.append({"key": "lessons", "label": "One line on each loss",
                      "done": n >= budget and not missing,
                      "detail": (f"{len(losses) - len(missing)} of {len(losses)} written" if losses
                                 else "no losses" if n else "after your game"),
                      "missing": missing})
    else:
        if games:   # a Sunday game: not on the list, but not hidden either
            items.append({"key": "games", "label": "No games on Sunday", "done": False,
                          "detail": f"{len(games)} played", "over": True})
        items.append({"key": "endgame", "label": "Endgame drill or a book chapter · 30 min", "done": "endgame" in ticks,
                      "detail": "tick when done", "href": PRACTICE_URL, "external": True, "manual": True})
        items.append({"key": "week", "label": "A look at your week", "done": "week" in ticks,
                      "detail": "process numbers, the games that went wrong", "href": "/chess", "manual": True})

    return {"date": ds, "theme": theme, "items": items, "done": all(i["done"] for i in items),
            "count": sum(1 for i in items if i["done"])}


def streak(con: sqlite3.Connection, today: date) -> dict:
    """Days with the whole list done, from the plan's first day. Today counts once it's done."""
    start = date.fromisoformat(PLAN_START)
    if today < start:
        return {"current": 0, "best": 0, "days": 0, "done": 0, "missed": []}
    done_days, d = {}, start
    while d <= today:
        done_days[d] = day(con, d, today)["done"]
        d += timedelta(days=1)
    best = run = 0
    for k in sorted(done_days):
        run = run + 1 if done_days[k] else 0
        best = max(best, run)
    cur, d = 0, today if done_days[today] else today - timedelta(days=1)
    while d >= start and done_days.get(d):
        cur += 1
        d -= timedelta(days=1)
    past = [k for k in done_days if k < today]
    return {"current": cur, "best": best, "days": len(past) + 1, "done": sum(done_days.values()),
            "missed": [k.isoformat() for k in past if not done_days[k]][-7:]}


def record(con: sqlite3.Connection, today: date | None = None) -> dict:
    """Today's checklist, and what's left of my puzzles stored for later (daily_log)."""
    today = today or date.today()
    out = day(con, today, today)
    by = {i["key"]: i for i in out["items"]}
    own = _own_puzzles(con, today, today)
    lz = lichess_day(con, today.isoformat(), out["theme"]["key"])
    con.execute("""INSERT INTO daily_log (date, tactics_min, personal_puzzles, lichess_puzzles, games, reviews,
                   puzzles_left, source) VALUES (?,?,?,?,?,?,?, 'auto')
                   ON CONFLICT(date) DO UPDATE SET tactics_min=excluded.tactics_min,
                   personal_puzzles=excluded.personal_puzzles, lichess_puzzles=excluded.lichess_puzzles,
                   games=excluded.games, reviews=excluded.reviews, puzzles_left=excluded.puzzles_left""",
                (today.isoformat(), lz["minutes"], own["reviewed"], lz["n"], len(_games(con, today.isoformat())),
                 sum(1 for g in _games(con, today.isoformat()) if g["lesson"]), own["left"]))
    con.commit()
    return {"done": out["done"], "count": out["count"], "of": len(out["items"]),
            "open": [k for k, i in by.items() if not i["done"]]}


PLAN_MINUTES = 60              # "The daily hour"


def minutes(con: sqlite3.Connection, d: date) -> dict:
    """Time on chess that day: Lichess (gaps between puzzles), my puzzles (answer times), games (their length)."""
    ds = d.isoformat()
    lz = lichess_day(con, ds, theme_of_week(d)["key"])["minutes"]
    own = con.execute("SELECT COALESCE(SUM(MIN(COALESCE(seconds, 60), 300)), 0) FROM puzzle_reviews "
                      "WHERE substr(reviewed_at, 1, 10) = ?", (ds,)).fetchone()[0] / 60
    games = sum((g["duration_s"] or 0) for g in con.execute(
        f"SELECT duration_s FROM games WHERE account=? AND local_date=? AND {LIVE}", (current_account(con), ds))) / 60
    total = round(lz + own + games)
    return {"lichess": round(lz), "puzzles": round(own), "games": round(games), "total": total, "plan": PLAN_MINUTES}


def checklist(con: sqlite3.Connection, today: date | None = None) -> dict:
    today = today or date.today()
    record(con, today)
    return {**day(con, today, today), "streak": streak(con, today), "connected": connected(con),
            "minutes": minutes(con, today)}


def tick(con: sqlite3.Connection, item: str, done: bool, today: date | None = None) -> dict:
    if item not in MANUAL:
        raise ValueError(f"only {sorted(MANUAL)} are ticked by hand")
    d = (today or date.today()).isoformat()
    if done:
        con.execute("INSERT OR IGNORE INTO chess_ticks (local_date, item, at) VALUES (?,?,?)", (d, item, _now()))
    else:
        con.execute("DELETE FROM chess_ticks WHERE local_date=? AND item=?", (d, item))
    con.commit()
    return checklist(con, today)
