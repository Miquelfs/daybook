"""
Where the rest of the plan takes your fitness, at the share of it you actually ride.

  done      what you've ridden of the plan so far, by planned load (blocks.session_tss): a 5-hour long
            ride weighs more than a recovery spin. Sessions a tour / match replaced on purpose don't
            count as planned; the race and today onwards aren't judged yet. Also split out for long
            rides and key sessions, the ones the 312 rests on.
  scenarios fitness (CTL) and form (TSB) the day before the race if you ride 100 % / 85 % / your rate /
            60 % of every remaining session — the same 42 / 7-day model as training_load_daily —
            plus the peak on the way and the share you need to reach the race-day target.
"""

from __future__ import annotations

import math
import sqlite3
from datetime import date, timedelta

K_CTL, K_ATL = 1 - math.exp(-1 / 42), 1 - math.exp(-1 / 7)
SCENARIOS = (1.0, 0.85, 0.6)
# set aside on purpose — not planned work you missed
REPLACED = ("No bike", "Covered by", "Swapped for")


def _is_race(s) -> bool:
    t = (s["session_type"] or "").lower()
    return t.startswith("race") and "simulation" not in t


def done(conn: sqlite3.Connection, goal_id: int, today: date) -> dict:
    from domains.training.blocks import session_tss
    rows = conn.execute("SELECT * FROM plan_sessions WHERE goal_id=? AND session_date < ?",
                        (goal_id, today.isoformat())).fetchall()
    tot = {"all": [0.0, 0.0], "long": [0, 0], "key": [0, 0]}
    n_plan = n_done = 0
    for s in rows:
        if _is_race(s) or (s["status"] == "displaced" and (s["schedule_note"] or "").startswith(REPLACED)):
            continue
        ok = s["status"] == "completed"
        load = session_tss(conn, s)
        tot["all"][0] += load
        tot["all"][1] += load if ok else 0
        n_plan += 1
        n_done += ok
        r = s["role"] if "role" in s.keys() else None
        for k in ("long", "key"):
            if r == k or (k == "long" and r == "long2"):
                tot[k][0] += 1
                tot[k][1] += ok
    planned, ridden = tot["all"]
    return {
        "rate": round(ridden / planned, 2) if planned else None,
        "load_planned": round(planned), "load_done": round(ridden),
        "sessions": [n_done, n_plan],
        "long": [tot["long"][1], tot["long"][0]], "key": [tot["key"][1], tot["key"][0]],
    }


def _daily_plan(conn, goal_id: int, start: date, race: date) -> dict[date, float]:
    from domains.training.blocks import session_tss
    out: dict[date, float] = {}
    for s in conn.execute("SELECT * FROM plan_sessions WHERE goal_id=? AND status='pending' AND session_date >= ? "
                          "AND session_date < ?", (goal_id, start.isoformat(), race.isoformat())).fetchall():
        if _is_race(s):
            continue
        d = date.fromisoformat(s["session_date"])
        out[d] = out.get(d, 0.0) + session_tss(conn, s)
    return out


def _run(ctl: float, atl: float, d: date, race: date, plan: dict[date, float], share: float) -> dict:
    peak, peak_d = ctl, d
    while d < race:
        t = plan.get(d, 0.0) * share
        ctl += (t - ctl) * K_CTL
        atl += (t - atl) * K_ATL
        if ctl > peak:
            peak, peak_d = ctl, d
        d += timedelta(days=1)
    return {"race_eve": round(ctl), "form": round(ctl - atl), "peak": round(peak), "peak_date": peak_d.isoformat()}


def project(conn: sqlite3.Connection, goal_id: int, target: float, today: date | None = None) -> dict | None:
    today = today or date.today()
    g = conn.execute("SELECT race_date FROM race_goals WHERE id=?", (goal_id,)).fetchone()
    try:
        row = conn.execute("SELECT date, ctl, atl FROM training_load_daily WHERE sport='combined' AND date <= ? "
                           "AND ctl IS NOT NULL ORDER BY date DESC LIMIT 1", (today.isoformat(),)).fetchone()
    except sqlite3.OperationalError:
        return None
    if g is None or row is None:
        return None
    race = date.fromisoformat(g["race_date"])
    start = max(today, date.fromisoformat(row["date"]) + timedelta(days=1))
    plan = _daily_plan(conn, goal_id, start, race)
    so_far = done(conn, goal_id, today)

    shares = list(SCENARIOS)
    you = so_far["rate"]
    if you is not None and all(abs(you - s) >= 0.04 for s in shares):
        shares.append(you)
    rows = []
    for sh in sorted(set(shares), reverse=True):
        r = _run(row["ctl"], row["atl"], start, race, plan, sh)
        rows.append({"share": round(sh, 2), "yours": you is not None and abs(sh - you) < 0.04, **r})

    # the least you can ride and still arrive at the target
    need = None
    if _run(row["ctl"], row["atl"], start, race, plan, 1.0)["race_eve"] >= target:
        lo, hi = 0.0, 1.0
        for _ in range(16):
            mid = (lo + hi) / 2
            if _run(row["ctl"], row["atl"], start, race, plan, mid)["race_eve"] >= target:
                hi = mid
            else:
                lo = mid
        need = round(hi, 2)
    # the taper: what the other depth would give, at your rate and in full
    from domains.training.taper import factor, mode_of
    gr = conn.execute("SELECT * FROM race_goals WHERE id=?", (goal_id,)).fetchone()
    mode = mode_of(gr)
    alt_mode = "standard" if mode == "light" else "light"
    alt_plan = {d: v * factor(alt_mode, d, race) / factor(mode, d, race) for d, v in plan.items()}
    share = you if you is not None else 1.0
    cur, alt = (_run(row["ctl"], row["atl"], start, race, p_, share) for p_ in (plan, alt_plan))
    alt_need = None
    if _run(row["ctl"], row["atl"], start, race, alt_plan, 1.0)["race_eve"] >= target:
        lo, hi = 0.0, 1.0
        for _ in range(16):
            mid = (lo + hi) / 2
            if _run(row["ctl"], row["atl"], start, race, alt_plan, mid)["race_eve"] >= target:
                hi = mid
            else:
                lo = mid
        alt_need = round(hi, 2)
    taper = {"mode": mode, "alt_mode": alt_mode, "share": round(share, 2),
             "now": cur, "alt": alt, "alt_needed_share": alt_need,
             "drop": cur["peak"] - cur["race_eve"]}
    return {"done": so_far, "scenarios": rows, "needed_share": need, "target": target, "taper": taper,
            "remaining_load": round(sum(plan.values())), "from": start.isoformat()}
