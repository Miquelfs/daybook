"""
Run benchmarks that set the run zones from what you actually ran.

  race    A race (or a hard solo effort) of 20–180 min → threshold HR and threshold pace.
          The threshold is roughly what you can hold for an hour: a longer race is run a
          little below it, a shorter one a little above, so both are scaled to 60 min
          (pace: Riegel, exponent 1.06; HR: a gentler 0.02 per doubling-ish).
          E.g. Palma half 2026-03-22 — 21.2 km in 1h40 at 179 bpm → ~181 bpm, ~4:35/km.

  drift   The aerobic-threshold test (Uphill Athlete / Friel "Pa:HR"): 15 min warm-up, then
          60 min on flat ground at one steady HR. Pace drifting from HR by < 5 % between the
          two halves of the steady hour means you were at or under the aerobic threshold, so
          that HR is it; more drift means it is lower. The result becomes athlete_zones.aerobic_hr,
          the top of run Z2 (domains.training.hr_zones).
"""

from __future__ import annotations

from domains.health.compute_activity_metrics import _find_stream, _load_streams

RUN_TYPES = ("running", "trail_running", "treadmill_running", "track_running", "road_running")
WARMUP_MIN = 15
DRIFT_OK_PCT = 5.0


def _activity(conn, activity_id: str):
    a = conn.execute("""SELECT id, date, activity_type, name, duration_seconds, moving_time_seconds, distance_meters,
                               avg_heart_rate FROM activities WHERE id=?""", (activity_id,)).fetchone()
    if a is None:
        raise ValueError(f"activity {activity_id} not found")
    return a


def day_run(conn, d: str):
    """The longest run on a day — what a test session on that day was."""
    return conn.execute(
        f"""SELECT id FROM activities WHERE date=? AND activity_type IN ({','.join('?' * len(RUN_TYPES))})
            ORDER BY COALESCE(moving_time_seconds, duration_seconds) DESC LIMIT 1""",
        (d, *RUN_TYPES)).fetchone()


def from_race(distance_km: float, time_s: float, avg_hr: float | None) -> dict:
    """Threshold pace (s/km) and HR from a race effort."""
    if distance_km <= 0 or time_s <= 0:
        raise ValueError("a race needs distance and time")
    minutes = time_s / 60
    if not 20 <= minutes <= 180:
        raise ValueError("use a race of 20 min – 3 h: shorter or longer says little about the threshold")
    scale = minutes / 60
    pace = time_s / distance_km
    out = {"threshold_pace_s_per_km": round(pace / scale ** 0.06), "race_pace_s_per_km": round(pace),
           "minutes": round(minutes)}
    if avg_hr:
        out["threshold_hr"] = round(avg_hr * scale ** 0.02)
    return out


def race_from_activity(conn, activity_id: str) -> dict:
    a = _activity(conn, activity_id)
    t = a["moving_time_seconds"] or a["duration_seconds"]
    out = from_race((a["distance_meters"] or 0) / 1000, t or 0, a["avg_heart_rate"])
    return {**out, "activity_id": a["id"], "date": a["date"], "name": a["name"],
            "distance_km": round((a["distance_meters"] or 0) / 1000, 2), "time_s": t, "avg_hr": a["avg_heart_rate"]}


def drift(hr: list, speed: list, total_s: float, warmup_min: float = WARMUP_MIN) -> dict:
    """Pace:HR decoupling over the steady part (after the warm-up, last 2 min dropped)."""
    pairs = [(h, v) for h, v in zip(hr, speed)]
    n = len(pairs)
    if n < 120 or not total_s:
        raise ValueError("no heart-rate / speed recording for this run")
    dt = total_s / n
    lo, hi = int(warmup_min * 60 / dt), n - int(120 / dt)
    steady = [(h, v) for h, v in pairs[lo:hi] if h and h > 60 and v and v > 1.0]   # moving, HR read
    if len(steady) * dt < 40 * 60:
        raise ValueError("the steady part is under 40 min — the test needs ~60 min after the warm-up")
    mid = len(steady) // 2

    def ef(xs):
        return (sum(v for _, v in xs) / len(xs)) / (sum(h for h, _ in xs) / len(xs))

    first, second = ef(steady[:mid]), ef(steady[mid:])
    pct = (first - second) / first * 100
    avg_hr = sum(h for h, _ in steady) / len(steady)
    hr1 = sum(h for h, _ in steady[:mid]) / mid
    if pct <= DRIFT_OK_PCT:
        aet = round(hr1)                       # held without drifting: the aerobic threshold is at least here
        verdict = ("Under 5 % drift — your aerobic threshold is at least this heart rate"
                   + (". Little drift: re-test ~5 bpm higher to find the ceiling." if pct < 2.5 else "."))
    else:
        aet = round(hr1 - min(10, 2 + (pct - DRIFT_OK_PCT) * 1.5))
        verdict = "Over 5 % drift — that heart rate is above your aerobic threshold; Z2 now ends lower."
    return {"decoupling_pct": round(pct, 1), "avg_hr": round(avg_hr), "first_half_hr": round(hr1),
            "steady_min": round(len(steady) * dt / 60), "aerobic_hr": aet, "verdict": verdict}


def drift_from_activity(conn, activity_id: str) -> dict:
    a = _activity(conn, activity_id)
    streams = _load_streams(conn, activity_id)
    hr = _find_stream(streams, "directheartrate", "heart_rate", "heartrate", "direct_heart_rate") or []
    sp = _find_stream(streams, "directspeed", "speed", "direct_speed", "enhanced_speed") or []
    m = min(len(hr), len(sp))
    out = drift(hr[:m], sp[:m], a["duration_seconds"] or a["moving_time_seconds"] or 0)
    return {**out, "activity_id": a["id"], "date": a["date"]}


# ── the drift-test session ───────────────────────────────────────────────────

DRIFT_TYPE = "Test - Run aerobic drift (outdoor)"


def drift_session(threshold_hr: float | None, aerobic_hr: float | None = None) -> dict:
    """15 min warm-up, 60 min at one heart rate (the current top of Z2), 5 min easy."""
    target = round(aerobic_hr or (threshold_hr or 181) * 0.84)
    return {"type": DRIFT_TYPE, "duration": 80, "intensity_zone": "Z2", "role": "key", "structure": [
        {"kind": "steady", "label": "Warm-up", "duration_min": 15, "zone": "Z1",
         "cue": "Easy, let the heart rate settle. Chest strap, not the wrist sensor"},
        {"kind": "steady", "label": "Steady hour", "duration_min": 60, "zone": "Z2",
         "cue": f"Hold {target - 1}–{target + 1} bpm the whole hour — let the pace do what it wants. Flat route, "
                f"no stops, no surges, cool time of day. Water only"},
        {"kind": "steady", "label": "Cool-down", "duration_min": 5, "zone": "Z1"},
    ]}


def schedule_drift(conn, goal_id: int, on: str) -> int:
    """Add the drift test to a plan on a day (the re-plan may move it within its week)."""
    import json
    from datetime import date
    g = conn.execute("SELECT plan_start_date FROM race_goals WHERE id=?", (goal_id,)).fetchone()
    if g is None:
        raise ValueError("no such goal")
    z = conn.execute("SELECT * FROM athlete_zones WHERE sport='run' ORDER BY valid_from DESC LIMIT 1").fetchone()
    aet = z["aerobic_hr"] if z is not None and "aerobic_hr" in z.keys() else None
    s = drift_session(z["threshold_hr"] if z is not None else None, aet)
    week = (date.fromisoformat(on) - date.fromisoformat(g["plan_start_date"])).days // 7 + 1
    cur = conn.execute(
        """INSERT INTO plan_sessions (goal_id, session_date, original_date, week_number, session_type, discipline,
               duration_min, intensity_zone, is_optional, effective_duration_min, status, structure_json, role)
           VALUES (?,?,?,?,?,?,?,?,0,?,'pending',?,?)""",
        (goal_id, on, on, week, s["type"], "run", s["duration"], s["intensity_zone"], s["duration"],
         json.dumps(s["structure"]), s["role"]))
    conn.commit()
    return cur.lastrowid
