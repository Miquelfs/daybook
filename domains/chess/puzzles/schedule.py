"""Spaced repetition for my puzzles (SPEC §7.3) — port of ~/Desktop/chess/trainer.py, Pi-only state.

Leitner boxes, seen again after 1, 3, 7, 14, 30, 90 days:
  correct → next box · correct with the hint → same box · wrong (or "show answer") → box 0, tomorrow, lapse+1
Daily queue: everything due (oldest first), then up to NEW_PER_DAY new ones — the theme of the week
first, then hung material > missed punish > missed mate > other, newest games first.
A puzzle wrong LEECH_LAPSES times is a leech: it opens with Claude's explanation, and is flagged for one.
A wrong answer comes back at the end of the same session in the browser (not recorded twice).
"""

from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime, timedelta, timezone

INTERVALS = [1, 3, 7, 14, 30, 90]
NEW_PER_DAY = 10
DAILY_MAX = 20          # puzzles a day in all (due first): more due than this waits for tomorrow
LEECH_LAPSES = 4
KIND_ORDER = "CASE p.kind WHEN 'hung_material' THEN 0 WHEN 'missed_punish' THEN 1 WHEN 'missed_mate' THEN 2 ELSE 3 END"

THEME_OF = {  # Lichess theme of the week → my puzzle themes that train the same thing
    "hangingPiece": "hangingPiece", "mateIn1": "mateIn1", "mateIn2": "mateIn2",
}


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def new_seen_today(con: sqlite3.Connection, today: str) -> int:
    """Puzzles whose first ever review was today."""
    return con.execute("""SELECT COUNT(*) FROM (SELECT puzzle_id, MIN(local_day) d FROM
                            (SELECT puzzle_id, substr(reviewed_at, 1, 10) local_day FROM puzzle_reviews)
                          GROUP BY puzzle_id) WHERE d = ?""", (today,)).fetchone()[0]


def puzzle_out(con: sqlite3.Connection, r: sqlite3.Row, with_facts: bool = True) -> dict:
    d = {k: r[k] for k in r.keys() if k not in ("analysis", "accepted", "solution", "themes")}
    d["accepted"] = json.loads(r["accepted"] or "[]")
    d["solution"] = json.loads(r["solution"] or "[]")
    d["themes"] = json.loads(r["themes"] or "[]")
    d["analysis"] = json.loads(r["analysis"]) if r["analysis"] else None
    d["repeats"] = con.execute("SELECT COUNT(*) FROM puzzle_reviews WHERE puzzle_id=? AND answer_uci=?",
                               (r["id"], r["played_uci"])).fetchone()[0]
    f = con.execute("SELECT * FROM puzzle_flags WHERE puzzle_id=?", (r["id"],)).fetchone()
    d["flag"] = dict(f) if f else None
    d["leech"] = (r["lapses"] or 0) >= LEECH_LAPSES if "lapses" in r.keys() else False
    if with_facts:
        from domains.chess.analysis import explain
        d["why"] = explain.puzzle_explanation(r["fen"], r["played_san"], d["solution"], r["refutation"])
    return d


def done_today(con: sqlite3.Connection, today: str) -> int:
    return con.execute("SELECT COUNT(DISTINCT puzzle_id) FROM puzzle_reviews WHERE substr(reviewed_at, 1, 10) = ?",
                       (today,)).fetchone()[0]


def _room(con: sqlite3.Connection, today_s: str) -> tuple[int, int]:
    """(due allowed, new allowed) today, within DAILY_MAX and NEW_PER_DAY."""
    total = max(0, DAILY_MAX - done_today(con, today_s))
    due = con.execute("""SELECT COUNT(*) FROM puzzle_state s JOIN puzzles p ON p.id = s.puzzle_id
                         WHERE s.due <= ? AND p.retired = 0""", (today_s,)).fetchone()[0]
    due_n = min(due, total)
    return due_n, max(0, min(NEW_PER_DAY - new_seen_today(con, today_s), total - due_n))


def queue(con: sqlite3.Connection, today: date | None = None, theme: str | None = None) -> list[dict]:
    """Today's puzzles still to do: due (oldest first), then new — never more than DAILY_MAX a day in all.
    Answered ones move to a later day, so asking again only returns what's left."""
    today_s = (today or date.today()).isoformat()
    due_n, room = _room(con, today_s)
    due = con.execute("""SELECT p.*, s.box, s.lapses, s.due FROM puzzles p JOIN puzzle_state s ON s.puzzle_id = p.id
                         WHERE s.due <= ? AND p.retired = 0 ORDER BY s.due, s.box LIMIT ?""", (today_s, due_n)).fetchall()
    mine = THEME_OF.get(theme or "")
    first = "CASE WHEN p.themes LIKE ? THEN 0 ELSE 1 END," if mine else ""
    params = ([f'%"{mine}"%'] if mine else []) + [room]
    new = con.execute(f"""SELECT p.*, NULL AS box, 0 AS lapses, NULL AS due FROM puzzles p
                          WHERE p.retired = 0 AND p.id NOT IN (SELECT puzzle_id FROM puzzle_state)
                          ORDER BY {first} {KIND_ORDER}, p.game_date DESC, p.ply LIMIT ?""", params).fetchall()
    return [puzzle_out(con, r) for r in list(due) + list(new)]


def left_today(con: sqlite3.Connection, today: date | None = None) -> int:
    """How long today's queue is (due + the new ones still allowed), without building it."""
    today_s = (today or date.today()).isoformat()
    due_n, room = _room(con, today_s)
    unseen = con.execute("""SELECT COUNT(*) FROM puzzles p WHERE p.retired = 0
                            AND p.id NOT IN (SELECT puzzle_id FROM puzzle_state)""").fetchone()[0]
    return due_n + min(unseen, room)


def one(con: sqlite3.Connection, puzzle_id: int) -> dict | None:
    r = con.execute("""SELECT p.*, s.box, COALESCE(s.lapses, 0) AS lapses, s.due FROM puzzles p
                       LEFT JOIN puzzle_state s ON s.puzzle_id = p.id WHERE p.id = ?""", (puzzle_id,)).fetchone()
    return puzzle_out(con, r) if r else None


def answer(con: sqlite3.Connection, puzzle_id: int, correct: bool, hint: bool = False, answer_uci: str | None = None,
           seconds: float | None = None, device: str | None = None, today: date | None = None) -> dict:
    p = con.execute("SELECT played_uci FROM puzzles WHERE id=?", (puzzle_id,)).fetchone()
    if p is None:
        raise KeyError(puzzle_id)
    today = today or date.today()
    repeated = int(bool(answer_uci) and answer_uci == p["played_uci"])
    con.execute("""INSERT INTO puzzle_reviews (puzzle_id, reviewed_at, correct, hint, answer_uci, seconds,
                   repeated_game_move, device) VALUES (?,?,?,?,?,?,?,?)""",
                (puzzle_id, f"{today.isoformat()}T{datetime.now().strftime('%H:%M:%S')}", int(correct), int(hint),
                 answer_uci, seconds, repeated, device))
    s = con.execute("SELECT box, lapses FROM puzzle_state WHERE puzzle_id=?", (puzzle_id,)).fetchone()
    box, lapses = (s["box"], s["lapses"] or 0) if s else (None, 0)
    if not correct:
        box, lapses = 0, lapses + 1
    elif hint:
        box = box if box is not None else 0
    else:
        box = min((box + 1) if box is not None else 1, len(INTERVALS) - 1)
    due = (today + timedelta(days=INTERVALS[box])).isoformat()
    con.execute("""INSERT INTO puzzle_state (puzzle_id, box, due, lapses, last_reviewed) VALUES (?,?,?,?,?)
                   ON CONFLICT(puzzle_id) DO UPDATE SET box=excluded.box, due=excluded.due, lapses=excluded.lapses,
                   last_reviewed=excluded.last_reviewed""", (puzzle_id, box, due, lapses, _now()))
    leech = lapses >= LEECH_LAPSES
    if leech:
        con.execute("INSERT OR IGNORE INTO puzzle_flags (puzzle_id, flagged_at, question) VALUES (?,?,?)",
                    (puzzle_id, _now(), f"Leech: wrong {lapses} times — what am I not seeing?"))
    con.commit()
    return {"box": box, "due": due, "lapses": lapses, "leech": leech, "repeated_game_move": bool(repeated)}


def flag(con: sqlite3.Connection, puzzle_id: int, question: str | None) -> dict:
    con.execute("""INSERT INTO puzzle_flags (puzzle_id, flagged_at, question) VALUES (?,?,?)
                   ON CONFLICT(puzzle_id) DO UPDATE SET question=excluded.question, flagged_at=excluded.flagged_at""",
                (puzzle_id, _now(), (question or "").strip()[:500]))
    con.commit()
    return dict(con.execute("SELECT * FROM puzzle_flags WHERE puzzle_id=?", (puzzle_id,)).fetchone())


def pending_flags(con: sqlite3.Connection) -> list[dict]:
    """For /explain-puzzles in Claude Code on the Mac: every flagged puzzle still without an explanation."""
    rows = con.execute("""SELECT p.*, f.question, f.flagged_at, s.box, COALESCE(s.lapses, 0) AS lapses, s.due
                          FROM puzzle_flags f JOIN puzzles p ON p.id = f.puzzle_id
                          LEFT JOIN puzzle_state s ON s.puzzle_id = p.id
                          WHERE f.explanation IS NULL ORDER BY f.flagged_at""").fetchall()
    out = []
    for r in rows:
        d = puzzle_out(con, r)
        d["question"] = r["question"]
        out.append(d)
    return out


def explain_flag(con: sqlite3.Connection, puzzle_id: int, explanation: str, by: str = "claude-code") -> None:
    text = (explanation or "").strip()
    if not text:
        raise ValueError("empty explanation")
    cur = con.execute("UPDATE puzzle_flags SET explanation=?, explained_at=?, explained_by=? WHERE puzzle_id=?",
                      (text[:4000], _now(), by, puzzle_id))
    if cur.rowcount == 0:
        raise KeyError(puzzle_id)
    con.commit()


def stats(con: sqlite3.Connection, today: date | None = None) -> dict:
    today = today or date.today()
    week = (today - timedelta(days=7)).isoformat()
    r = con.execute("SELECT COUNT(*) n, SUM(correct) c, SUM(repeated_game_move) rep FROM puzzle_reviews "
                    "WHERE reviewed_at >= ?", (week,)).fetchone()
    total = con.execute("SELECT COUNT(*) FROM puzzles WHERE retired = 0").fetchone()[0]
    seen = con.execute("SELECT COUNT(*) FROM puzzle_state").fetchone()[0]
    due = con.execute("SELECT COUNT(*) FROM puzzle_state s JOIN puzzles p ON p.id = s.puzzle_id "
                      "WHERE s.due <= ? AND p.retired = 0", (today.isoformat(),)).fetchone()[0]
    return {
        "total": total, "seen": seen,
        "mastered": con.execute("SELECT COUNT(*) FROM puzzle_state WHERE box >= 4").fetchone()[0],
        "due": _room(con, today.isoformat())[0], "due_all": due,
        "new_today": max(0, left_today(con, today) - _room(con, today.isoformat())[0]),
        "left_today": left_today(con, today), "daily_max": DAILY_MAX,
        "leeches": con.execute("SELECT COUNT(*) FROM puzzle_state WHERE lapses >= ?", (LEECH_LAPSES,)).fetchone()[0],
        "week_reviews": r["n"] or 0, "week_correct": r["c"] or 0, "week_repeated_game_move": r["rep"] or 0,
        "done_today": con.execute("SELECT COUNT(*) FROM puzzle_reviews WHERE substr(reviewed_at, 1, 10) = ?",
                                  (today.isoformat(),)).fetchone()[0],
    }
