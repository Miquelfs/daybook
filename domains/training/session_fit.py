"""
A session's steps, fitted to the minutes it has on the day — always exactly.

A session's length moves: the template's minutes × the plan's volume factor, then cut by a roster
window, the coach or a recovery week. The steps follow by design, never by a filler. This
is what the plan, the day, the session sheet, the watch / MyWhoosh push and the ride
analysis all show (workout_push.trimmed_structure → prescribed()).

Longer than its steps
  · a test: a longer cool-down (nothing extra before or after an all-out effort)
  · a ride / run with an aerobic block of its own (Z2 ride, "aerobic finish"): that block grows
  · an interval session: the warm-up grows to 20 min (better primed for the work), then an
    aerobic block goes after the set, before the cool-down — Z2 volume on tired legs, the 312's
    later hours. Under 5 min isn't a block: it goes to the cool-down.
Shorter than its steps
  aerobic blocks shrink (to 10 min), then the cool-down (to 5) and the warm-up (to 10), then whole
  repeats go (as few as it takes), and what that frees is given back by the rules above.
"""

from __future__ import annotations

import math

WARM_MAX, WARM_MIN, COOL_MIN, BLOCK_MIN, AEROBIC_MIN = 20, 10, 5, 5, 10


def step_min(s: dict) -> float:
    if s.get("kind") == "intervals":
        return (s.get("reps") or 1) * ((s.get("work_min") or 0) + (s.get("rest_min") or 0))
    if s.get("kind") == "steady":
        return s.get("duration_min") or 0
    return 0


def total(st: list[dict]) -> float:
    return sum(step_min(s) for s in st)


def _roles(st: list[dict]):
    steady = [i for i, s in enumerate(st) if s.get("kind") == "steady"]
    warm = steady[0] if steady and steady[0] == 0 and st[0].get("zone") == "Z1" else None
    cool = (steady[-1] if steady and steady[-1] == len(st) - 1 and steady[-1] != warm
            and st[-1].get("zone") == "Z1" and len(st) > 1 else None)
    aerobic = [i for i in steady if i not in (warm, cool) and st[i].get("zone") in ("Z1", "Z2")]
    sets = [i for i, s in enumerate(st) if s.get("kind") == "intervals"]
    return warm, cool, aerobic, sets


def _aerobic_block(minutes: int, run: bool) -> dict:
    cue = ("Easy Z2 by heart rate after the set — relaxed form, aerobic time on tired legs" if run else
           "Steady Z2 after the set, 65–72% FTP, cadence 85–95 — aerobic volume on tired legs, "
           "like the 312's later hours. Drink, take a gel if it's long")
    return {"kind": "steady", "label": "Aerobic block", "duration_min": minutes, "zone": "Z2", "cue": cue}


def _grow(st: list[dict], extra: int, is_test: bool, run: bool) -> list[dict]:
    if extra <= 0:
        return st
    warm, cool, aerobic, sets = _roles(st)
    add = lambda i, m: st.__setitem__(i, dict(st[i], duration_min=(st[i].get("duration_min") or 0) + m))
    if is_test:
        add(cool if cool is not None else (warm if warm is not None else len(st) - 1), extra)
        return st
    if aerobic:
        add(max(aerobic, key=lambda i: st[i].get("duration_min") or 0), extra)
        return st
    if sets and warm is not None:
        g = max(0, min(extra, WARM_MAX - (st[warm].get("duration_min") or 0)))
        if g:
            add(warm, g)
            extra -= g
    if extra >= BLOCK_MIN and sets:
        at = cool if cool is not None else len(st)
        st.insert(at, _aerobic_block(extra, run))
    elif extra:
        add(cool if cool is not None else (warm if warm is not None else len(st) - 1), extra)
    return st


def fit(structure: list[dict], minutes: int, session_type: str | None = None, discipline: str | None = None) -> list[dict]:
    """The steps, summing to exactly `minutes`."""
    st = [dict(s) for s in structure]
    if not st or not minutes:
        return st
    is_test = (session_type or "").lower().startswith("test")
    run = discipline == "running"
    gap = minutes - total(st)
    if gap >= 0:
        return _grow(st, round(gap), is_test, run)

    cut = -gap
    warm, cool, aerobic, sets = _roles(st)
    for i in sorted(aerobic, key=lambda i: -(st[i].get("duration_min") or 0)):     # 1. aerobic blocks
        d = st[i].get("duration_min") or 0
        take = min(cut, max(0, d - AEROBIC_MIN))
        st[i] = dict(st[i], duration_min=d - take)
        cut -= take
    for i, floor in ((cool, COOL_MIN), (warm, WARM_MIN)):                           # 2. cool-down, warm-up
        if cut > 0 and i is not None:
            d = st[i].get("duration_min") or 0
            take = min(cut, max(0, d - floor))
            st[i] = dict(st[i], duration_min=d - take)
            cut -= take
    if cut > 0 and sets:                                                            # 3. whole repeats
        i = max(sets, key=lambda i: step_min(st[i]))
        rep = (st[i].get("work_min") or 0) + (st[i].get("rest_min") or 0)
        drop = min((st[i].get("reps") or 1) - 1, math.ceil(cut / max(1, rep)))
        if drop > 0:
            st[i] = dict(st[i], reps=(st[i].get("reps") or 1) - drop)
    gap = minutes - total(st)
    if gap > 0:
        return _grow(st, round(gap), is_test, run)
    if gap < 0:                                                                     # one rep still too long
        for i in (cool, warm):
            if gap < 0 and i is not None:
                d = st[i].get("duration_min") or 0
                take = min(-gap, max(0, d - 5))
                st[i] = dict(st[i], duration_min=d - take)
                gap += take
    return st


def needed(structure: list[dict]) -> float:
    """The shortest the session can be without losing a rep: aerobic blocks at their floor,
    warm-up and cool-down at theirs."""
    warm, cool, aerobic, _ = _roles(structure)
    t = total(structure)
    for i in aerobic:
        t -= max(0, (structure[i].get("duration_min") or 0) - AEROBIC_MIN)
    if cool is not None:
        t -= max(0, (structure[cool].get("duration_min") or 0) - COOL_MIN)
    if warm is not None:
        t -= max(0, (structure[warm].get("duration_min") or 0) - WARM_MIN)
    return t


# ── before 9 Dec 2026 ────────────────────────────────────────────────────────
# What the watch / MyWhoosh were sent until this module existed: the main steady block trimmed, then
# repeats dropped; a session longer than its steps got a generic Z2 "Endurance" block before the
# cool-down. Kept so a ride from then is compared with the steps it was actually given.
FIT_SINCE = "2026-12-09"


def legacy(structure: list[dict], eff: int, session_type: str | None) -> list[dict]:
    st = [dict(s) for s in structure]

    def rep_min(s):
        return (s.get("work_min") or 0) + (s.get("rest_min") or 0)

    cut = max(0, total(st) - eff)
    if cut:
        steady_idx = [i for i, s in enumerate(st) if s.get("kind") == "steady"]
        if steady_idx:
            i = max(steady_idx, key=lambda i: st[i].get("duration_min") or 0)
            before = st[i].get("duration_min") or 0
            st[i] = dict(st[i], duration_min=max(5, before - cut))
            cut -= before - st[i]["duration_min"]
        reps_idx = [i for i, s in enumerate(st) if s.get("kind") == "intervals" and (s.get("reps") or 1) > 1]
        if cut > 0 and reps_idx:
            i = max(reps_idx, key=lambda i: st[i]["reps"] * rep_min(st[i]))
            drop = min(st[i]["reps"] - 1, round(cut / max(1, rep_min(st[i])) - 0.01))
            st[i] = dict(st[i], reps=st[i]["reps"] - drop)
    extra = eff - total(st)
    if extra >= 3:
        last_cool = len(st) - 1 if st and st[-1].get("kind") == "steady" and st[-1].get("zone") == "Z1" \
            and len(st) > 1 else None
        z2 = [i for i, s in enumerate(st) if s.get("kind") == "steady" and s.get("zone") == "Z2" and i > 0]
        if (session_type or "").lower().startswith("test") and last_cool is not None:
            st[last_cool] = dict(st[last_cool], duration_min=st[last_cool]["duration_min"] + extra)
        elif z2:
            i = max(z2, key=lambda i: st[i].get("duration_min") or 0)
            st[i] = dict(st[i], duration_min=(st[i].get("duration_min") or 0) + extra)
        else:
            st.insert(last_cool if last_cool is not None else len(st),
                      {"kind": "steady", "label": "Endurance", "duration_min": extra, "zone": "Z2",
                       "cue": "steady Zone 2 to the session's full length"})
    return st


def repair(conn) -> int:
    """Pending sessions planned shorter than their own steps (the 312's late sweet-spot / climb / threshold
    days: 4× 15 in 90') get the length the steps need, so no repeat is dropped; the day's length
    follows (× the plan's volume factor) unless a recovery week / taper set it. Idempotent."""
    import json
    try:
        rows = conn.execute(
            """SELECT p.id, p.duration_min, p.effective_duration_min, p.structure_json, p.discipline,
                      p.eff_override, COALESCE(g.volume_factor, 1.0) AS vf
               FROM plan_sessions p JOIN race_goals g ON g.id = p.goal_id
               WHERE p.status IN ('pending', 'displaced') AND p.structure_json IS NOT NULL
                 AND p.discipline IN ('cycling', 'running')""").fetchall()
    except Exception:
        return 0
    n = 0
    for r in rows:
        try:
            st = json.loads(r["structure_json"])
        except ValueError:
            continue
        if any(s.get("kind") not in ("steady", "intervals") for s in st):
            continue
        need = round(total(st))
        if not r["duration_min"] or need <= r["duration_min"]:
            continue
        eff = r["effective_duration_min"]
        if not r["eff_override"] and eff == round(r["duration_min"] * r["vf"]):
            eff = round(need * r["vf"])
        conn.execute("UPDATE plan_sessions SET duration_min=?, effective_duration_min=? WHERE id=?", (need, eff, r["id"]))
        n += 1
    conn.commit()
    return n


def tests_own_length(conn) -> int:
    """Test sessions planned at their own length: the re-plan used to scale them by the plan's volume
    factor (the 80' drift test became 88', and the run read as 9 % short). Completed ones too, so
    Planned vs actual is fair. A hand-set length (eff_override) stays. Idempotent."""
    try:
        cur = conn.execute(
            """UPDATE plan_sessions SET effective_duration_min = duration_min
               WHERE lower(session_type) LIKE 'test%' AND duration_min IS NOT NULL AND eff_override IS NULL
                 AND COALESCE(effective_duration_min, -1) != duration_min""")
        conn.commit()
        return cur.rowcount
    except Exception:                                   # noqa: BLE001
        return 0
