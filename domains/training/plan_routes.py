"""
Template routes → the plan's sessions.

A template session can name a route (`"route": "<stem>"`, a GPX in plan_templates/routes/). The
session it became gets that GPX as its course — map, climbs and profile on the day view, and a
course on Coll — while its duration and structure stay the plan's (unlike a tour day, whose
course sets its time).

Sessions are found by week + type + role, not by id: regenerating or re-placing the plan makes
new rows, so `sync()` runs after every materialise and on API startup and is idempotent. Only
pending sessions are given a route; one already ridden keeps the course it had. Courses whose
session is gone are dropped (session_courses + Coll's auto course) — template routes only.
"""

from __future__ import annotations

import json
import sqlite3
from functools import lru_cache
from pathlib import Path

ROUTES_DIR = Path(__file__).parent / "plan_templates" / "routes"


@lru_cache(maxsize=None)
def gpx(stem: str) -> str:
    return (ROUTES_DIR / f"{stem}.gpx").read_text(encoding="utf-8")


@lru_cache(maxsize=None)
def course(stem: str) -> dict:
    from domains.training import gpx_course
    return gpx_course.parse(gpx(stem))


def wanted(template: list[dict]) -> list[tuple[int, str, str]]:
    """(template week, session type, route stem) for every routed session of a template."""
    return [(w["week"], s["type"], s["route"]) for w in template for s in w["sessions"] if s.get("route")]


def _drop_orphans(conn, names: set[str]) -> int:
    """Template-route courses whose session is gone (the plan was rebuilt). Only these — a tour day's or
    the race's course is never touched here."""
    if not names:
        return 0
    marks = ",".join("?" * len(names))
    gone = [r[0] for r in conn.execute(
        f"""SELECT c.session_id FROM session_courses c LEFT JOIN plan_sessions p ON p.id = c.session_id
            WHERE p.id IS NULL AND c.name IN ({marks})""", tuple(names))]
    for sid in gone:
        conn.execute("DELETE FROM session_courses WHERE session_id=?", (sid,))
    try:
        conn.execute(f"""DELETE FROM coll_courses WHERE auto=1 AND name IN ({marks})
                         AND session_id NOT IN (SELECT id FROM plan_sessions)""", tuple(names))
    except sqlite3.OperationalError:                 # no coll_courses table (tests, old DB)
        pass
    return len(gone)


def sync(conn, goal_id: int | None = None) -> dict:
    """Give each routed template session's live session its course. Returns what changed."""
    from domains.training import blocks
    from domains.training.plan_templates import TEMPLATES, get_template_key
    blocks.ensure_courses(conn)
    attached, names = 0, set()
    q = "SELECT * FROM race_goals WHERE status='active'" + (" AND id=?" if goal_id else "")
    for g in conn.execute(q, (goal_id,) if goal_id else ()).fetchall():
        template = TEMPLATES.get(get_template_key(g["race_type"], g["variant"])) or []
        routes = wanted(template)
        if not routes:
            continue
        last = conn.execute("SELECT MAX(week_number) FROM plan_sessions WHERE goal_id=?", (g["id"],)).fetchone()[0]
        if not last:
            continue
        offset = len(template) - last                 # a plan started late keeps the template's LAST weeks
        names |= {course(stem)["name"] for _, _, stem in routes}
        for week, stype, stem in routes:
            s = conn.execute(
                """SELECT id FROM plan_sessions WHERE goal_id=? AND week_number=? AND session_type=? AND role='long'
                   AND status='pending' ORDER BY duration_min DESC LIMIT 1""",
                (g["id"], week - offset, stype)).fetchone()
            if not s:
                continue
            c = course(stem)
            have = conn.execute("SELECT name FROM session_courses WHERE session_id=?", (s["id"],)).fetchone()
            if have and have["name"] == c["name"]:
                continue
            conn.execute("INSERT OR REPLACE INTO session_courses (session_id, name, course_json) VALUES (?,?,?)",
                         (s["id"], c["name"], json.dumps(c)))
            blocks._to_coll(conn, s["id"], gpx(stem), c["name"])
            attached += 1
    dropped = _drop_orphans(conn, names)
    conn.commit()
    if attached:
        try:
            from domains.coll.courses import kick_if_needed
            kick_if_needed(conn)
        except Exception:                             # noqa: BLE001 — Coll never breaks the plan
            pass
    return {"attached": attached, "dropped": dropped}
