"""The pre-game check (D1b): opened before every game — by hand or by an iPhone Shortcut when the
chess.com app opens — it reads chess.com right then and says Play, Review first or Stop.

Rules, in order (TRAINING_PLAN.md §3–4):
  1. tilted                         → stop
  2. 2 losses in a row today        → stop for today
  3. no games planned today (Sunday) → stop
  4. today's games already played   → stop
  5. last game lost and no lesson   → review: one line on where it turned, then play
  6. Mon–Fri, Lichess puzzles not done yet → train: the theme of the week first, then the game
  7. bored                          → stop: do the theme of the week on Lichess instead
  8. otherwise                      → play (once you've said why: training)

Every check is stored (gate_checks) with the reason you tapped and, after the next sync, the game
you then started (played_url) — so "do I play worse when bored?" and "do I follow the check?" become
numbers. /chess/gate/pass answers the Shortcut: "go" right after a Play, so opening chess.com from the
check doesn't send you straight back to it.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime, timedelta, timezone

from domains.chess.plan import DAILY_GAMES, STOP_AFTER_LOSSES, theme_of_week
from domains.chess.summary import LIVE, current_account

REASONS = ("training", "bored", "tilted")
PASS_MINUTES = 3        # a Play stays valid this long for the Shortcut
REUSE_MINUTES = 2       # opening the check again within this reuses the open one
LINK_MINUTES = 30       # the game that starts within this after a check is the one it was for


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(t: datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def state(con: sqlite3.Connection, today: date, now: datetime | None = None) -> dict:
    now = now or _now()
    acc = current_account(con)
    todays = con.execute(f"SELECT url, result, time_class, rated FROM games WHERE account=? AND local_date=? AND {LIVE} "
                         f"ORDER BY start_utc", (acc, today.isoformat())).fetchall()
    in_row = 0
    for g in reversed(todays):
        if g["result"] != "loss":
            break
        in_row += 1
    last = con.execute("SELECT url, result, opp_name, opp_rating, my_rating, end_time, opening, local_date, how "
                       "FROM games WHERE account=? AND time_class != 'daily' ORDER BY end_time DESC LIMIT 1",
                       (acc,)).fetchone()
    lesson = None
    if last:
        r = con.execute("SELECT lesson FROM reviews WHERE url=?", (last["url"],)).fetchone()
        lesson = r["lesson"] if r and r["lesson"] else None
    return {
        "today": today.isoformat(),
        "games_today": len(todays),
        "budget": DAILY_GAMES[today.weekday()],
        "losses_in_row": in_row,
        "fast_today": sum(1 for g in todays if g["time_class"] in ("blitz", "bullet")),
        "last": None if not last else {
            "url": last["url"], "result": last["result"], "how": last["how"], "opp_name": last["opp_name"],
            "opp_rating": last["opp_rating"], "my_rating": last["my_rating"], "opening": last["opening"],
            "local_date": last["local_date"],
            "minutes_ago": max(0, round((now.timestamp() - last["end_time"]) / 60)),
            "lesson": lesson,
        },
        "theme": theme_of_week(today),
        "deep_session": deep_session(con),
        "tactics": tactics(con, today),
    }


def tactics(con: sqlite3.Connection, today: date) -> dict | None:
    """Today's Lichess puzzles, on the days they come before the game (Mon–Fri) and once Lichess is connected."""
    from domains.chess.today import connected, lichess_day
    if today.weekday() >= 5 or not connected(con):
        return None
    return lichess_day(con, today.isoformat(), theme_of_week(today)["key"])


def deep_session(con: sqlite3.Connection) -> dict | None:
    """Blunders/game in the first vs the third-or-later game of a session — quoted when the check says stop."""
    from domains.chess.summary import by_session
    g = {r["key"]: r for r in by_session(con)}
    a, b = g.get("first", {}), g.get("third_plus", {})
    if a.get("games", 0) >= 10 and b.get("games", 0) >= 10 and b["blunders"] > a["blunders"]:
        return {"first": a["blunders"], "third": b["blunders"], "games": b["games"]}
    return None


def verdict(st: dict, reason: str | None) -> tuple[str, str]:
    theme = st["theme"]["label"]
    last = st["last"]
    if reason == "tilted":
        return "stop", "Tilted is when pieces get hung. No rated game now — come back tomorrow."
    if st["losses_in_row"] >= STOP_AFTER_LOSSES:
        deep = st.get("deep_session")
        extra = (f" Your third game onwards: {deep['third']} blunders a game vs {deep['first']} in the first."
                 if deep else "")
        return "stop", f"{st['losses_in_row']} losses in a row today. Done for today — the next one won't win them back.{extra}"
    if st["budget"] == 0:
        return "stop", "Sunday: no games. Endgames, your weekly report and your own blunders."
    if st["games_today"] >= st["budget"]:
        n, b = st["games_today"], st["budget"]
        return "stop", f"Today's game{'s are' if b > 1 else ' is'} played ({n} of {b}). Tomorrow."
    if last and last["result"] == "loss" and not last["lesson"]:
        who = f" vs {last['opp_name']}" if last["opp_name"] else ""
        return "review", f"You lost your last game{who}. One line on where it turned, then play."
    tz = st.get("tactics")
    if tz and not tz["done"]:
        did = f" ({tz['n']} done so far)" if tz["n"] else ""
        return "train", f"Puzzles first: {tz['target']} {theme} puzzles on Lichess{did}. Then your game."
    if reason == "bored":
        return "stop", f"Bored isn't training. Do 15 minutes of {theme} puzzles instead."
    if reason is None:
        return "play", "Why are you playing?"
    return "play", "Go. Checks, captures, threats before every move — and use your clock: 15–30 s a move."


def open_check(con: sqlite3.Connection, today: date | None = None, now: datetime | None = None) -> dict:
    """The current check: a fresh one, or the one opened in the last REUSE_MINUTES."""
    now = now or _now()
    today = today or date.today()
    st = state(con, today, now)
    recent = con.execute("SELECT * FROM gate_checks WHERE asked_at >= ? ORDER BY id DESC LIMIT 1",
                         (_iso(now - timedelta(minutes=REUSE_MINUTES)),)).fetchone()
    if recent:
        v, why = verdict(st, recent["reason"])
        con.execute("UPDATE gate_checks SET verdict=?, why=?, state=? WHERE id=?",
                    (v, why, json.dumps(st), recent["id"]))
        con.commit()
        return out(con, recent["id"])
    v, why = verdict(st, None)
    cur = con.execute("INSERT INTO gate_checks (asked_at, local_date, reason, verdict, why, state) "
                      "VALUES (?,?,?,?,?,?)", (_iso(now), today.isoformat(), None, v, why, json.dumps(st)))
    con.commit()
    return out(con, cur.lastrowid)


def set_reason(con: sqlite3.Connection, check_id: int, reason: str, today: date | None = None) -> dict:
    if reason not in REASONS:
        raise ValueError(f"reason must be one of {REASONS}")
    row = con.execute("SELECT * FROM gate_checks WHERE id=?", (check_id,)).fetchone()
    if row is None:
        raise KeyError(check_id)
    st = state(con, today or date.fromisoformat(row["local_date"]))
    v, why = verdict(st, reason)
    con.execute("UPDATE gate_checks SET reason=?, verdict=?, why=?, state=? WHERE id=?",
                (reason, v, why, json.dumps(st), check_id))
    con.commit()
    return out(con, check_id)


def save_lesson(con: sqlite3.Connection, url: str, lesson: str) -> None:
    lesson = lesson.strip()
    if not lesson:
        raise ValueError("write one line")
    if not con.execute("SELECT 1 FROM games WHERE url=?", (url,)).fetchone():
        raise KeyError(url)
    con.execute("INSERT INTO reviews (url, lesson, created_at) VALUES (?,?,?) "
                "ON CONFLICT(url) DO UPDATE SET lesson=excluded.lesson", (url, lesson[:500], _iso(_now())))
    con.commit()


def out(con: sqlite3.Connection, check_id: int) -> dict:
    r = con.execute("SELECT * FROM gate_checks WHERE id=?", (check_id,)).fetchone()
    return {"id": r["id"], "asked_at": r["asked_at"], "reason": r["reason"], "verdict": r["verdict"],
            "why": r["why"], "state": json.loads(r["state"] or "{}"), "played_url": r["played_url"]}


def passes(con: sqlite3.Connection, now: datetime | None = None) -> bool:
    """For the Shortcut: a Play for training in the last PASS_MINUTES."""
    now = now or _now()
    r = con.execute("SELECT 1 FROM gate_checks WHERE verdict='play' AND reason='training' AND asked_at >= ? LIMIT 1",
                    (_iso(now - timedelta(minutes=PASS_MINUTES)),)).fetchone()
    return r is not None


def link_played(con: sqlite3.Connection) -> int:
    """Fill played_url: the first game started within LINK_MINUTES after each check."""
    n = 0
    for c in con.execute("SELECT id, asked_at FROM gate_checks WHERE played_url IS NULL").fetchall():
        end = _iso(datetime.strptime(c["asked_at"], "%Y-%m-%dT%H:%M:%SZ") + timedelta(minutes=LINK_MINUTES))
        g = con.execute("SELECT url FROM games WHERE start_utc >= ? AND start_utc <= ? ORDER BY start_utc LIMIT 1",
                        (c["asked_at"], end)).fetchone()
        if g:
            con.execute("UPDATE gate_checks SET played_url=? WHERE id=?", (g["url"], c["id"]))
            n += 1
    con.commit()
    return n


def stats(con: sqlite3.Connection, since: str) -> dict:
    """How the checks went: by reason, and how often you played after a Stop."""
    rows = con.execute("SELECT c.reason, c.verdict, c.played_url, g.result FROM gate_checks c "
                       "LEFT JOIN games g ON g.url = c.played_url WHERE c.local_date >= ?", (since,)).fetchall()
    by_reason = {}
    for k in REASONS:
        rs = [r for r in rows if r["reason"] == k]
        played = [r for r in rs if r["played_url"]]
        by_reason[k] = {"checks": len(rs), "played": len(played),
                        "won": sum(1 for r in played if r["result"] == "win")}
    stops = [r for r in rows if r["verdict"] == "stop"]
    return {"checks": len(rows), "by_reason": by_reason, "stops": len(stops),
            "played_after_stop": sum(1 for r in stops if r["played_url"])}
