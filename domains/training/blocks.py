"""
Camp / tour blocks — a deliberate block of riding that replaces the plan for a
date range (e.g. a bike tour in Taiwan).

Creating a block:
  1. pending plan sessions inside the range are set aside ('displaced', note
     "Replaced by tour: …") — not missed, not rescheduled;
  2. each riding day gets a pinned "Tour day" session (Z2), its duration
     estimated from the day's km and climbing (loaded touring: 24 km/h on the
     flat + 1 h per 800 m of climbing), so the real rides auto-link and count;
  3. the week after the block becomes a recovery week. A provisional (standard)
     one is set straight away; once you're back, `settle` sizes it on what you
     actually rode — form on the last day and real vs planned load — as light,
     standard or deep.
Riding days can carry a GPX course: the session then takes its time, load,
climbs and step-by-step structure from the route (see gpx_course), and the
course is kept in `session_courses` for the session sheet, the map and the
planned-vs-actual comparison. `projection` runs the fitness model forward
through the block and its recovery week.
Everything changed is recorded so deleting the block restores the plan exactly.

Re-plan (reflow) never places sessions on block days, the weekend planning
nudge stays quiet for weeks inside a block, and the AI coach is told the block
is deliberate.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import date, timedelta

FLAT_KMH = 24.0
CLIMB_M_PER_H = 800.0
RECOVERY_FACTOR = 0.6
RECOVERY_LONG_CAP = 120
# level → (duration factor, long-ride cap min, zones turned into Z2)
RECOVERY = {
    "light":    (0.8, 150, ("Z4", "Z5")),
    "standard": (RECOVERY_FACTOR, RECOVERY_LONG_CAP, ("Z3", "Z4", "Z5")),
    "deep":     (0.5, 90, ("Z3", "Z4", "Z5")),
}
RECOVERY_NOTE = {
    "light": "Easier week after {name}: the tour was lighter than planned, so only the hard work is softened",
    "standard": "Recovery after {name} — easy, let it absorb",
    "deep": "Deep recovery after {name}: you came back very tired — keep everything short and easy",
}


def _apply_recovery(conn, goal_id: int, name: str, end: str, level: str, from_date: str | None = None) -> list[dict]:
    """Soften the 7 days after `end` (from `from_date` on); returns what to restore."""
    from domains.training.reflow import _ensure_columns
    _ensure_columns(conn)
    factor, cap, demote = RECOVERY[level]
    r_start = (date.fromisoformat(end) + timedelta(days=1)).isoformat()
    if from_date and from_date > r_start:
        r_start = from_date
    r_end = (date.fromisoformat(end) + timedelta(days=7)).isoformat()
    done = []
    for r in conn.execute(
            """SELECT id, session_type, intensity_zone, effective_duration_min, duration_min, role FROM plan_sessions
               WHERE goal_id=? AND status='pending' AND session_date BETWEEN ? AND ?
                 AND lower(session_type) != 'race day'""", (goal_id, r_start, r_end)).fetchall():
        eff = r["effective_duration_min"] or r["duration_min"] or 0
        stype = (r["session_type"] or "").lower()
        if stype.startswith("strength"):
            new_eff, new_zone = max(25, round(eff * (0.7 if level != "light" else 0.9))), r["intensity_zone"]
        elif r["intensity_zone"] in demote or stype.startswith("test"):
            new_eff, new_zone = max(30, round(eff * factor)), "Z2"
        elif (r["role"] or "") in ("long", "long2") or eff >= 150:
            new_eff, new_zone = min(eff, cap), "Z2"
        else:
            new_eff, new_zone = max(20, round(eff * factor)), r["intensity_zone"]
        done.append({"id": r["id"], "eff": eff, "zone": r["intensity_zone"]})
        conn.execute("UPDATE plan_sessions SET effective_duration_min=?, eff_override=?, intensity_zone=?, schedule_note=? "
                     "WHERE id=?", (new_eff, new_eff, new_zone, RECOVERY_NOTE[level].format(name=name), r["id"]))
    return done


def _restore_recovery(conn, entries: list[dict]) -> None:
    from domains.training.reflow import _ensure_columns
    _ensure_columns(conn)
    for r in entries:
        conn.execute("UPDATE plan_sessions SET effective_duration_min=?, eff_override=NULL, intensity_zone=?, "
                     "schedule_note=CASE WHEN status='pending' THEN NULL ELSE schedule_note END "
                     "WHERE id=? AND status IN ('pending', 'displaced')", (r["eff"], r["zone"], r["id"]))


def ensure_table(conn) -> None:
    conn.execute("""CREATE TABLE IF NOT EXISTS training_blocks (
        id           INTEGER PRIMARY KEY AUTOINCREMENT,
        goal_id      INTEGER NOT NULL,
        kind         TEXT NOT NULL DEFAULT 'tour',     -- tour | camp
        name         TEXT NOT NULL,
        start_date   TEXT NOT NULL,
        end_date     TEXT NOT NULL,
        days_json    TEXT NOT NULL DEFAULT '[]',       -- [{date, km, climb_m, note, optional}]
        changes_json TEXT NOT NULL DEFAULT '{}',       -- what to undo
        created_at   TEXT DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')))""")
    conn.commit()


def ensure_courses(conn) -> None:
    conn.execute("""CREATE TABLE IF NOT EXISTS session_courses (
        session_id   INTEGER PRIMARY KEY,
        name         TEXT,
        course_json  TEXT NOT NULL,                    -- gpx_course.parse() output
        created_at   TEXT DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')))""")


def _to_coll(conn, session_id: int, gpx: str, name: str) -> None:
    """Every routed day becomes a course on Coll, the bike computer (built by its worker;
    the API request that called us kicks it). Never lets Coll break the plan."""
    try:
        from domains.coll.courses import attach_session
        attach_session(conn, session_id, gpx, name)
    except sqlite3.OperationalError:                 # no coll_courses table (tests, old DB)
        pass


def course_for(conn, session_id: int) -> dict | None:
    try:
        r = conn.execute("SELECT course_json FROM session_courses WHERE session_id=?", (session_id,)).fetchone()
        c = json.loads(r[0]) if r else None
    except (sqlite3.OperationalError, ValueError):
        return None
    if c and c.get("descent_m") is None and c.get("profile"):    # courses stored before descent was kept
        c["descent_m"] = max(0, round(c["climb_m"] - (c["profile"][-1][1] - c["profile"][0][1])))
    return c


def stage_of(conn, session_id: int) -> dict | None:
    """Where a routed tour day sits in its tour: stage n of N and its share of the distance."""
    s = conn.execute("SELECT goal_id, session_date FROM plan_sessions WHERE id=?", (session_id,)).fetchone()
    b = block_for(conn, s["session_date"]) if s else None
    if not b:
        return None
    rows = conn.execute(
        "SELECT p.id, c.course_json FROM plan_sessions p JOIN session_courses c ON c.session_id = p.id "
        "WHERE p.goal_id=? AND p.session_type LIKE ? AND p.session_date BETWEEN ? AND ? ORDER BY p.session_date",
        (s["goal_id"], f"Cycling - {b['kind'].title()} day", b["start_date"], b["end_date"])).fetchall()
    ids = [r["id"] for r in rows]
    if session_id not in ids:
        return None
    kms = [json.loads(r["course_json"]).get("km") or 0 for r in rows]
    total = sum(kms) or 1
    return {"n": ids.index(session_id) + 1, "of": len(ids), "block": b["name"], "total_km": round(total),
            "share_pct": round(kms[ids.index(session_id)] / total * 100)}


def estimate_minutes(km: float, climb_m: float) -> int:
    return int(round((km / FLAT_KMH + (climb_m or 0) / CLIMB_M_PER_H) * 60 / 5) * 5)


def block_for(conn, d: str) -> sqlite3.Row | None:
    try:
        return conn.execute("SELECT * FROM training_blocks WHERE start_date <= ? AND end_date >= ? LIMIT 1",
                            (d, d)).fetchone()
    except sqlite3.OperationalError:
        return None


def _week_number_for(conn, goal_id: int, d: str) -> int:
    r = conn.execute("SELECT plan_start_date FROM race_goals WHERE id=?", (goal_id,)).fetchone()
    if not r or not r[0]:
        return 1
    return max(1, (date.fromisoformat(d) - date.fromisoformat(r[0])).days // 7 + 1)


def create(conn, goal_id: int, name: str, start: str, end: str, days: list[dict], kind: str = "tour") -> dict:
    ensure_table(conn)
    if end < start:
        raise ValueError("end before start")
    overlap = conn.execute(
        "SELECT name FROM training_blocks WHERE goal_id=? AND start_date <= ? AND end_date >= ?",
        (goal_id, end, start)).fetchone()
    if overlap:
        raise ValueError(f"overlaps '{overlap[0]}'")
    from domains.training.reflow import _ensure_columns
    _ensure_columns(conn)
    label = f"Replaced by {kind}: {name}"
    changes: dict = {"displaced": [], "tour_sessions": [], "recovery": []}

    # 1. set the plan aside inside the block
    for r in conn.execute(
            "SELECT id, session_type FROM plan_sessions WHERE goal_id=? AND status='pending' "
            "AND session_date BETWEEN ? AND ? AND lower(session_type) != 'race day'",
            (goal_id, start, end)).fetchall():
        conn.execute("UPDATE plan_sessions SET status='displaced', schedule_note=? WHERE id=?", (label, r["id"]))
        changes["displaced"].append(r["id"])

    # 2. one pinned Tour day per riding day (from its GPX course when there is one)
    ensure_courses(conn)
    for d in days:
        course = None
        if d.get("gpx"):
            from domains.training import gpx_course
            course = gpx_course.parse(d["gpx"], d.get("note"))
            d["km"], d["climb_m"] = course["km"], course["climb_m"]
            d["note"] = d.get("note") or course["name"]
        km = float(d.get("km") or 0)
        if km <= 0 or not (start <= d["date"] <= end):
            continue
        note = d.get("note") or ""
        if course:
            from domains.training.gpx_course import structure as course_structure
            mins = course["minutes"]
            structure = course_structure(course, f"{name}: {note}".strip(": ") or name)
        else:
            mins = estimate_minutes(km, float(d.get("climb_m") or 0))
            structure = [{"kind": "steady", "label": f"{name}: {note}".strip(": ") or name, "duration_min": mins, "zone": "Z2",
                          "cue": f"{km:.0f} km · {int(d.get('climb_m') or 0)} m — conversational Z2, climbs low Z3 max; "
                                 f"eat from minute 20"}]
        cur = conn.execute(
            """INSERT INTO plan_sessions (goal_id, session_date, original_date, week_number, session_type, discipline,
                   duration_min, intensity_zone, is_optional, effective_duration_min, status, structure_json,
                   is_displaced, role, schedule_note)
               VALUES (?,?,?,?,?, 'cycling', ?, 'Z2', ?, ?, 'pending', ?, 1, ?, ?)""",
            (goal_id, d["date"], d["date"], _week_number_for(conn, goal_id, d["date"]),
             f"Cycling - {kind.title()} day", mins, 1 if d.get("optional") else 0, mins, json.dumps(structure),
             "long" if mins >= 150 else "easy", f"{kind.title()}: {name}" + (f" — {note}" if note else "")))
        changes["tour_sessions"].append(cur.lastrowid)
        if course:
            conn.execute("INSERT OR REPLACE INTO session_courses (session_id, name, course_json) VALUES (?,?,?)",
                         (cur.lastrowid, course["name"], json.dumps(course)))
            _to_coll(conn, cur.lastrowid, d["gpx"], f"{name} · {course['name']}")
        d.pop("gpx", None)                       # the course lives in session_courses, not in days_json

    # 3. the week after: a provisional standard recovery, sized for real once you're back (settle)
    changes["recovery"] = _apply_recovery(conn, goal_id, name, end, "standard")
    changes["recovery_level"] = "provisional"
    changes["planned_tss"] = round(sum(session_tss(conn, r) for r in conn.execute(
        "SELECT * FROM plan_sessions WHERE id IN ({})".format(",".join("?" * len(changes["tour_sessions"]))),
        changes["tour_sessions"]).fetchall())) if changes["tour_sessions"] else 0

    cur = conn.execute(
        """INSERT INTO training_blocks (goal_id, kind, name, start_date, end_date, days_json, changes_json)
           VALUES (?,?,?,?,?,?,?)""",
        (goal_id, kind, name, start, end, json.dumps(days), json.dumps(changes)))
    conn.commit()
    return get(conn, cur.lastrowid)


# ── away without a bike ──────────────────────────────────────────────────────

NO_BIKE = "no_bike"
LONG_RUN_MIN = 70            # the week's long ride becomes a long easy run
EXTRA_RUN_MIN = 40           # and a second easy run in a week that had 3+ rides
RUN_CAP_WEEK_MIN = 210       # running in a no-bike week stays under ~3.5 h — tendons, not lungs, are the limit


def create_no_bike(conn, goal_id: int, name: str, start: str, end: str) -> dict:
    """A trip without a bike (Christmas away): the rides inside it are set aside, runs and gym stay
    where they are (pinned — the re-plan won't move bike work onto those days), each week's long ride
    becomes a long easy run and a week that had three or more rides gets one more easy run — the
    aerobic base keeps ticking without ramping the running past ~3.5 h a week. No recovery week after:
    it's a lighter stretch, not a big one."""
    ensure_table(conn)
    if end < start:
        raise ValueError("end before start")
    overlap = conn.execute(
        "SELECT name FROM training_blocks WHERE goal_id=? AND start_date <= ? AND end_date >= ?",
        (goal_id, end, start)).fetchone()
    if overlap:
        raise ValueError(f"overlaps '{overlap[0]}'")
    from domains.training.b_race import _insert, _steady, easy_run
    from domains.training.reflow import _ensure_columns
    _ensure_columns(conn)
    ch: dict = {"displaced": [], "tour_sessions": [], "pinned": [], "recovery": [], "no_bike": True}
    rows = conn.execute(
        "SELECT * FROM plan_sessions WHERE goal_id=? AND status='pending' AND session_date BETWEEN ? AND ? "
        "AND lower(session_type) != 'race day' ORDER BY session_date", (goal_id, start, end)).fetchall()
    rides = [r for r in rows if r["discipline"] == "cycling"]
    others = [r for r in rows if r["discipline"] != "cycling"]
    for r in rides:
        conn.execute("UPDATE plan_sessions SET status='displaced', schedule_note=? WHERE id=?",
                     (f"No bike: {name}", r["id"]))
        ch["displaced"].append(r["id"])
    for r in others:
        if not r["is_displaced"]:
            conn.execute("UPDATE plan_sessions SET is_displaced=1 WHERE id=?", (r["id"],))
            ch["pinned"].append(r["id"])

    def eff(r):
        return r["effective_duration_min"] or r["duration_min"] or 0

    a, b = date.fromisoformat(start), date.fromisoformat(end)
    weeks: dict[date, list] = {}
    for r in rides:
        d = date.fromisoformat(r["session_date"])
        weeks.setdefault(d - timedelta(days=d.weekday()), []).append(r)
    for monday, rs in sorted(weeks.items()):
        days = [monday + timedelta(days=i) for i in range(7) if a <= monday + timedelta(days=i) <= b]
        busy = {r["session_date"] for r in others}
        run_min = sum(eff(r) for r in others if date.fromisoformat(r["session_date"]) in days)
        free = [d for d in days if d.isoformat() not in busy]
        longs = [r for r in rs if (r["role"] or "") in ("long", "long2") or eff(r) >= 150]
        long_day = None
        if longs and free:
            want = date.fromisoformat(longs[0]["session_date"])
            long_day = want if want in free else max(free, key=lambda d: (d.weekday() >= 5, -abs((d - want).days)))
            mins = min(LONG_RUN_MIN, max(0, RUN_CAP_WEEK_MIN - run_min))
            if mins >= 40:
                run = {"type": "Running - Long Easy Run", "duration": mins, "zone": "Z2", "role": "run", "structure": [
                    _steady("Long easy run", mins, "Z2", "conversational — walk the steep bits; this is the week's long ride")]}
                ch["tour_sessions"].append(_insert(conn, goal_id, long_day, run, f"No bike: {name} — the long ride, on foot",
                                                   pinned=True))
                run_min += mins
                free.remove(long_day)
        if len(rs) >= 3 and run_min + EXTRA_RUN_MIN <= RUN_CAP_WEEK_MIN:
            spaced = [d for d in free if long_day is None or abs((d - long_day).days) > 1]
            if spaced:
                d = spaced[len(spaced) // 2]
                ch["tour_sessions"].append(_insert(conn, goal_id, d, easy_run(None, EXTRA_RUN_MIN),
                                                   f"No bike: {name} — instead of a ride", pinned=True))
    cur = conn.execute(
        """INSERT INTO training_blocks (goal_id, kind, name, start_date, end_date, days_json, changes_json)
           VALUES (?,?,?,?,?,?,?)""", (goal_id, NO_BIKE, name, start, end, "[]", json.dumps(ch)))
    conn.commit()
    return get(conn, cur.lastrowid)


def delete(conn, block_id: int) -> None:
    """Undo a block exactly: remove its tour days, restore set-aside and recovery-week sessions."""
    ensure_table(conn)
    b = conn.execute("SELECT * FROM training_blocks WHERE id=?", (block_id,)).fetchone()
    if not b:
        raise ValueError("block not found")
    ch = json.loads(b["changes_json"] or "{}")
    ensure_courses(conn)
    for sid in ch.get("tour_sessions", []):
        gone = conn.execute("DELETE FROM plan_sessions WHERE id=? AND status != 'completed'", (sid,)).rowcount
        if gone:
            conn.execute("DELETE FROM session_courses WHERE session_id=?", (sid,))
            try:
                from domains.coll.courses import detach_session
                detach_session(conn, sid)
            except sqlite3.OperationalError:
                pass
    for sid in ch.get("displaced", []):
        conn.execute("UPDATE plan_sessions SET status='pending', schedule_note=NULL WHERE id=? AND status='displaced'",
                     (sid,))
    for sid in ch.get("pinned", []):
        conn.execute("UPDATE plan_sessions SET is_displaced=0 WHERE id=? AND status='pending'", (sid,))
    _restore_recovery(conn, ch.get("recovery", []))
    _undo_travel(conn, ch.get("travel") or {})
    conn.execute("DELETE FROM training_blocks WHERE id=?", (block_id,))
    conn.commit()


# ── travel days around the riding: an easy Z2 or nothing ─────────────────────

TRAVEL_TYPE = "Cycling - Travel easy"
TRAVEL_MAX_BEFORE = 7
TRAVEL_Z2_MIN = 45


def _undo_travel(conn, tr: dict) -> None:
    for sid in tr.get("sessions", []):
        conn.execute("DELETE FROM plan_sessions WHERE id=? AND status != 'completed'", (sid,))
    for sid in tr.get("displaced", []):
        conn.execute("UPDATE plan_sessions SET status='pending', schedule_note=NULL WHERE id=? AND status='displaced'",
                     (sid,))


def set_travel(conn, block_id: int, days: list[dict]) -> dict:
    """Travel days of a tour: [{date, mode: 'z2'|'rest'}]. Days before the block (up to a week) pull its
    start back, so the plan steps aside there too; a 'z2' day gets one short easy ride, a 'rest' day nothing.
    Replaces any earlier travel days; delete() undoes it with the rest of the block."""
    ensure_table(conn)
    b = conn.execute("SELECT * FROM training_blocks WHERE id=?", (block_id,)).fetchone()
    if not b:
        raise ValueError("block not found")
    from domains.training.reflow import _ensure_columns
    _ensure_columns(conn)
    ch = json.loads(b["changes_json"] or "{}")
    old = ch.get("travel") or {}
    _undo_travel(conn, old)
    start = old.get("orig_start") or b["start_date"]
    earliest = (date.fromisoformat(start) - timedelta(days=TRAVEL_MAX_BEFORE)).isoformat()
    riding = {r[0] for r in conn.execute("SELECT session_date FROM plan_sessions WHERE id IN ({})".format(
        ",".join("?" * len(ch.get("tour_sessions", [])))), ch.get("tour_sessions", []))}
    wanted = {}
    for d in days:
        if d.get("mode") not in ("z2", "rest"):
            continue
        if not (earliest <= d["date"] <= b["end_date"]) or d["date"] in riding:
            raise ValueError(f"{d['date']} can't be a travel day")
        wanted[d["date"]] = d["mode"]
    new_start = min([start, *wanted])
    tr: dict = {"orig_start": start, "days": [{"date": k, "mode": v} for k, v in sorted(wanted.items())],
                "displaced": [], "sessions": []}
    # the plan steps aside on the days the block now also covers
    for r in conn.execute(
            "SELECT id, session_date, session_type, discipline, effective_duration_min, duration_min, intensity_zone "
            "FROM plan_sessions WHERE goal_id=? AND status='pending' AND session_date BETWEEN ? AND ? "
            "AND lower(session_type) != 'race day'",
            (b["goal_id"], new_start, (date.fromisoformat(start) - timedelta(days=1)).isoformat())).fetchall():
        conn.execute("UPDATE plan_sessions SET status='displaced', schedule_note=? WHERE id=?",
                     (f"Travel: {b['name']}", r["id"]))
        tr["displaced"].append(r["id"])
    for d, mode in sorted(wanted.items()):
        if mode != "z2":
            continue
        mins = TRAVEL_Z2_MIN
        cur = conn.execute(
            """INSERT INTO plan_sessions (goal_id, session_date, original_date, week_number, session_type, discipline,
                   duration_min, intensity_zone, is_optional, effective_duration_min, eff_override, status,
                   structure_json, is_displaced, role, schedule_note)
               VALUES (?,?,?,?,?, 'cycling', ?, 'Z2', 1, ?, ?, 'pending', ?, 1, 'easy', ?)""",
            (b["goal_id"], d, d, _week_number_for(conn, b["goal_id"], d), TRAVEL_TYPE, mins, mins, mins,
             json.dumps([{"kind": "steady", "label": "Easy spin — travel days", "duration_min": mins, "zone": "Z2",
                          "cue": "Conversational only, nothing harder: legs moving, fresh for the tour. "
                                 "Skip it if travel gets in the way"}]),
             f"Travel: {b['name']} — easy Z2 only"))
        tr["sessions"].append(cur.lastrowid)
    ch["travel"] = tr
    conn.execute("UPDATE training_blocks SET start_date=?, changes_json=? WHERE id=?",
                 (new_start, json.dumps(ch), block_id))
    conn.commit()
    return get(conn, block_id)


def get(conn, block_id: int) -> dict:
    b = conn.execute("SELECT * FROM training_blocks WHERE id=?", (block_id,)).fetchone()
    return _out(conn, b) if b else {}


def _out(conn, b) -> dict:
    days = json.loads(b["days_json"] or "[]")
    sessions = conn.execute(
        "SELECT id, session_date, status, effective_duration_min, completed_activity_id FROM plan_sessions "
        "WHERE goal_id=? AND session_type LIKE ? AND session_date BETWEEN ? AND ? ORDER BY session_date",
        (b["goal_id"], f"Cycling - {b['kind'].title()} day", b["start_date"], b["end_date"])).fetchall()
    done = sum(1 for s in sessions if s["status"] == "completed")
    ride_days = []
    for s in sessions:
        c = course_for(conn, s["id"])
        ride_days.append({"session_id": s["id"], "date": s["session_date"], "status": s["status"],
                          "minutes": s["effective_duration_min"],
                          "course": {k: c.get(k) for k in ("name", "km", "climb_m", "climb_raw_m", "high_m", "tss",
                                                            "avg_kmh", "profile")}
                          | {"tunnels": len(c["tunnels"]), "climbs": len(c["climbs"])} if c else None})
    ch = json.loads(b["changes_json"] or "{}")
    return {"id": b["id"], "goal_id": b["goal_id"], "kind": b["kind"], "name": b["name"],
            "start_date": b["start_date"], "end_date": b["end_date"], "days": days, "ride_days": ride_days,
            "riding_days": len(sessions), "done": done,
            "total_km": round(sum(float(d.get("km") or 0) for d in days)),
            "total_climb_m": int(sum(float(d.get("climb_m") or 0) for d in days)),
            "planned_hours": round(sum(s["effective_duration_min"] or 0 for s in sessions) / 60, 1),
            "travel": (ch.get("travel") or {}).get("days", []),
            "riding_start": (ch.get("travel") or {}).get("orig_start") or b["start_date"],
            "recovery": None if ch.get("no_bike") else _recovery_out(b),
            "projection": projection(conn, b),
            **(_no_bike_out(conn, b, ch) if ch.get("no_bike") else {})}


def _no_bike_out(conn, b, ch) -> dict:
    """A trip without a bike: what you do instead, day by day, and how much riding it set aside."""
    runs = conn.execute(
        "SELECT id, session_date, session_type, effective_duration_min, status FROM plan_sessions WHERE goal_id=? "
        "AND discipline != 'cycling' AND status IN ('pending', 'completed') AND session_date BETWEEN ? AND ? "
        "ORDER BY session_date", (b["goal_id"], b["start_date"], b["end_date"])).fetchall()
    gone = conn.execute(f"SELECT COALESCE(SUM(COALESCE(effective_duration_min, duration_min)), 0) FROM plan_sessions "
                        f"WHERE id IN ({','.join('?' * len(ch.get('displaced', []))) or 'NULL'})",
                        ch.get("displaced", [])).fetchone()[0] if ch.get("displaced") else 0
    return {"no_bike": {"instead": [{"session_id": r["id"], "date": r["session_date"],
                                     "type": r["session_type"].split(" - ", 1)[-1], "minutes": r["effective_duration_min"],
                                     "status": r["status"]} for r in runs],
                        "rides_set_aside": len(ch.get("displaced", [])), "ride_hours_set_aside": round(gone / 60, 1)}}


def list_blocks(conn, goal_id: int | None = None) -> list[dict]:
    ensure_table(conn)
    q = "SELECT * FROM training_blocks" + (" WHERE goal_id=?" if goal_id else "") + " ORDER BY start_date"
    return [_out(conn, b) for b in conn.execute(q, (goal_id,) if goal_id else ())]


def context_for_coach(conn, start: str, end: str) -> list[dict]:
    """Blocks overlapping [start − 14 d, end] for the AI coach prompt."""
    ensure_table(conn)
    s = (date.fromisoformat(start) - timedelta(days=14)).isoformat()
    return [{"name": b["name"], "kind": b["kind"], "from": b["start_date"], "to": b["end_date"],
             "recovery_week_after": None if b["kind"] == "no_bike" else
             [(date.fromisoformat(b["end_date"]) + timedelta(days=1)).isoformat(),
              (date.fromisoformat(b["end_date"]) + timedelta(days=7)).isoformat()]}
            for b in conn.execute("SELECT * FROM training_blocks WHERE end_date >= ? AND start_date <= ?", (s, end))]


# ── fitness projection ───────────────────────────────────────────────────────

ZONE_IF = {"Z1": 0.55, "Z2": 0.65, "Z3": 0.80, "Z4": 0.90, "Z5": 1.00}
GYM_TSS_H = 25


def session_tss(conn, s) -> float:
    """Planned load of one session: the course estimate for routed days, else minutes × IF² by zone."""
    c = course_for(conn, s["id"])
    if c and c.get("tss"):
        return float(c["tss"])
    mins = s["effective_duration_min"] or s["duration_min"] or 0
    if (s["discipline"] or "") not in ("cycling", "running", "swimming", "brick"):
        return mins / 60 * GYM_TSS_H
    if_ = ZONE_IF.get(s["intensity_zone"], 0.65)
    return mins / 60 * 100 * if_ ** 2


def projection(conn, b, today: date | None = None) -> dict | None:
    """Fitness / form from today through the block and its recovery week, if the plan is ridden as written."""
    import math
    today = today or date.today()
    try:
        row = conn.execute("SELECT date, ctl, atl FROM training_load_daily WHERE sport='combined' AND date <= ? "
                           "AND ctl IS NOT NULL ORDER BY date DESC LIMIT 1", (today.isoformat(),)).fetchone()
    except sqlite3.OperationalError:
        return None
    if not row:
        return None
    k_ctl, k_atl = 1 - math.exp(-1 / 42), 1 - math.exp(-1 / 7)
    ctl, atl = row["ctl"], row["atl"]
    start, end = date.fromisoformat(b["start_date"]), date.fromisoformat(b["end_date"])
    rec_end = end + timedelta(days=7)
    d = date.fromisoformat(row["date"]) + timedelta(days=1)
    snap: dict = {}
    block_tss = 0.0
    if d >= start:                                # block already under way / over — project from now
        snap["before"] = {"date": row["date"], "fitness": round(ctl), "form": round(ctl - atl)}
    while d <= rec_end:
        tss = sum(session_tss(conn, s) for s in conn.execute(
            "SELECT * FROM plan_sessions WHERE goal_id=? AND session_date=? AND status='pending'",
            (b["goal_id"], d.isoformat())).fetchall())
        if start <= d <= end:
            block_tss += tss
        if d == start:
            snap.setdefault("before", {"date": (d - timedelta(days=1)).isoformat(), "fitness": round(ctl),
                                       "form": round(ctl - atl)})
        ctl += (tss - ctl) * k_ctl
        atl += (tss - atl) * k_atl
        if d == end:
            snap["after_block"] = {"date": d.isoformat(), "fitness": round(ctl), "form": round(ctl - atl)}
        d += timedelta(days=1)
    snap["after_recovery"] = {"date": rec_end.isoformat(), "fitness": round(ctl), "form": round(ctl - atl)}
    if "before" in snap and "after_block" in snap:
        snap["fitness_gain"] = snap["after_block"]["fitness"] - snap["before"]["fitness"]
    snap["block_tss"] = round(block_tss)
    return snap


# ── after the trip: size the recovery week on what was actually ridden ───────

def _recovery_out(b) -> dict:
    ch = json.loads(b["changes_json"] or "{}")
    end = date.fromisoformat(b["end_date"])
    return {"level": ch.get("recovery_level", "provisional"), "settled": ch.get("settled"),
            "from": (end + timedelta(days=1)).isoformat(), "to": (end + timedelta(days=7)).isoformat()}


def recovery_level(form_end: float | None, actual_tss: float, planned_tss: float) -> str:
    over = planned_tss and actual_tss >= 1.15 * planned_tss
    if (form_end is not None and form_end <= -45) or over:
        return "deep"
    if form_end is None or form_end <= -20:
        return "standard"
    return "light"


def settle(conn, b, today: date | None = None) -> dict | None:
    """Once the block is over and its rides are in: replace the provisional recovery with the right-sized one."""
    today = today or date.today()
    ch = json.loads(b["changes_json"] or "{}")
    if ch.get("settled") or ch.get("no_bike") or date.fromisoformat(b["end_date"]) >= today:
        return None
    rows = conn.execute("SELECT date, daily_tss, ctl, atl FROM training_load_daily WHERE sport='combined' "
                        "AND date BETWEEN ? AND ? ORDER BY date", (b["start_date"], b["end_date"])).fetchall()
    last = rows[-1] if rows else None
    synced = last is not None and last["date"] == b["end_date"]
    if not synced and today < date.fromisoformat(b["end_date"]) + timedelta(days=2):
        return None                                   # give the last rides a day to sync
    actual = round(sum(r["daily_tss"] or 0 for r in rows))
    form_end = round(last["ctl"] - last["atl"]) if synced and last["ctl"] is not None else None
    level = recovery_level(form_end, actual, ch.get("planned_tss") or 0)
    _restore_recovery(conn, ch.get("recovery", []))
    ch["recovery"] = _apply_recovery(conn, b["goal_id"], b["name"], b["end_date"], level, today.isoformat())
    ch["recovery_level"] = level
    ch["settled"] = {"on": today.isoformat(), "actual_tss": actual, "planned_tss": ch.get("planned_tss"),
                     "form_end": form_end}
    conn.execute("UPDATE training_blocks SET changes_json=? WHERE id=?", (json.dumps(ch), b["id"]))
    conn.commit()
    return ch["settled"] | {"level": level}


def settle_finished(conn, today: date | None = None) -> int:
    """Settle every block that has ended. Cheap; safe to call on reads and nightly."""
    try:
        ensure_table(conn)
        return sum(1 for b in conn.execute("SELECT * FROM training_blocks WHERE end_date < ?",
                                           ((today or date.today()).isoformat(),)).fetchall()
                   if settle(conn, b, today))
    except sqlite3.OperationalError:
        return 0


# ── change a riding day's route ──────────────────────────────────────────────

def replace_course(conn, session_id: int, gpx: str) -> dict:
    """New GPX for one tour day: its time, structure, load and course follow; the rest of the block stays."""
    from domains.training import gpx_course
    s = conn.execute("SELECT * FROM plan_sessions WHERE id=?", (session_id,)).fetchone()
    if s is None or not (s["session_type"] or "").endswith((" Tour day", " Camp day")):
        raise ValueError("not a tour day")
    if s["status"] == "completed":
        raise ValueError("this day has been ridden already")
    b = block_for(conn, s["session_date"])
    course = gpx_course.parse(gpx)
    name = b["name"] if b else "Tour"
    structure = gpx_course.structure(course, f"{name}: {course['name']}")
    mins = course["minutes"]
    ensure_courses(conn)
    conn.execute("""UPDATE plan_sessions SET duration_min=?, effective_duration_min=?, structure_json=?, role=?,
                    schedule_note=? WHERE id=?""",
                 (mins, mins, json.dumps(structure), "long" if mins >= 150 else "easy",
                  f"{(b['kind'] if b else 'tour').title()}: {name} — {course['name']}", session_id))
    conn.execute("INSERT OR REPLACE INTO session_courses (session_id, name, course_json) VALUES (?,?,?)",
                 (session_id, course["name"], json.dumps(course)))
    _to_coll(conn, session_id, gpx, f"{name} · {course['name']}")
    if b:
        days = json.loads(b["days_json"] or "[]")
        days = [d for d in days if d.get("date") != s["session_date"]] + [
            {"date": s["session_date"], "km": course["km"], "climb_m": course["climb_m"], "note": course["name"],
             "optional": bool(s["is_optional"])}]
        ch = json.loads(b["changes_json"] or "{}")
        if not ch.get("settled"):
            ch["planned_tss"] = round(sum(session_tss(conn, r) for r in conn.execute(
                "SELECT * FROM plan_sessions WHERE id IN ({})".format(",".join("?" * len(ch.get("tour_sessions", [])))),
                ch.get("tour_sessions", [])).fetchall())) if ch.get("tour_sessions") else 0
        conn.execute("UPDATE training_blocks SET days_json=?, changes_json=? WHERE id=?",
                     (json.dumps(sorted(days, key=lambda d: d["date"])), json.dumps(ch), b["id"]))
    conn.commit()
    return get(conn, b["id"]) if b else {"session_id": session_id, "course": course["name"]}


if __name__ == "__main__":
    import sys
    from infrastructure.db.connection import get_connection
    if "--settle" in sys.argv:
        c = get_connection()
        print(f"blocks settled: {settle_finished(c)}", file=sys.stderr)
        c.close()
