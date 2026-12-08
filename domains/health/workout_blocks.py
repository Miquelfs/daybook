"""
What a structured ride actually was, block by block, and how each prescribed step went.

  blocks()  The ride cut into steady stretches from the power stream (the way intervals.icu
            shows a trainer workout: 15:12 @ 120 W Z1 · 14:46 @ 250 W Z4 · …). Change points are
            found on 10 s bins; stretches under a minute fold into their nearest neighbour and
            neighbours that differ by less than ~7 % merge.

  plan_steps() + steps()
            The linked plan session's steps *as they were sent to MyWhoosh / the watch*
            (workout_push.trimmed_structure: trimmed or filled to the session's length — the same
            function both pushes use, so the page lists exactly what the trainer ran), flattened
            rep by rep and laid on the recording's timeline. For rides with power the timeline
            is slid up to ±5 min to fit (a recording started a bit before the workout). Each step
            gets what was done in its window: time, average power / HR / cadence (pace for runs),
            and done · partial · skipped.
"""

from __future__ import annotations

import sqlite3

ZONES = [("Z1", 0.55), ("Z2", 0.75), ("Z3", 0.90), ("Z4", 1.05), ("Z5", 1.20), ("Z6", 1.50), ("Z7", 99.0)]
BIN = 10
MIN_BLOCK_S = 60


def _zone(w: float | None, ftp: float | None) -> str | None:
    if not w or not ftp:
        return None
    return next(z for z, hi in ZONES if w < hi * ftp)


def _mean(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def _tol(m: float) -> float:
    return max(20.0, 0.10 * m)


def blocks(pw: list, moving: list, hr: list | None, cad: list | None, ftp: float | None) -> list[dict] | None:
    """Steady stretches of a power recording. None when there's too little to cut."""
    raw = [(p or 0) if m else 0 for p, m in zip(pw, moving)]
    n = len(raw) // BIN
    if n < 12:
        return None
    bins = [sum(raw[i * BIN:(i + 1) * BIN]) / BIN for i in range(n)]

    # 1. change points: a new stretch when two bins in a row sit off the current mean
    segs: list[list] = [[0, 1, bins[0]]]                 # [first bin, end bin, sum]
    for i in range(1, n):
        a, b, s = segs[-1]
        m = s / (b - a)
        nxt = bins[i + 1] if i + 1 < n else bins[i]
        if abs(bins[i] - m) > _tol(m) and abs(nxt - m) > _tol(m):
            segs.append([i, i + 1, bins[i]])
        else:
            segs[-1][1], segs[-1][2] = i + 1, s + bins[i]

    def mean(sg):
        return sg[2] / (sg[1] - sg[0])

    # 2. short stretches (ramps, a spike) join the neighbour they're closest to
    changed = True
    while changed and len(segs) > 1:
        changed = False
        for k, sg in enumerate(segs):
            if (sg[1] - sg[0]) * BIN >= MIN_BLOCK_S:
                continue
            nb = [j for j in (k - 1, k + 1) if 0 <= j < len(segs)]
            j = min(nb, key=lambda j: abs(mean(segs[j]) - mean(sg)))
            lo, hi = min(j, k), max(j, k)
            segs[lo:hi + 1] = [[segs[lo][0], segs[hi][1], segs[lo][2] + segs[hi][2]]]
            changed = True
            break
    # 3. like neighbours merge
    k = 0
    while k + 1 < len(segs):
        a, b = mean(segs[k]), mean(segs[k + 1])
        if abs(a - b) <= max(12.0, 0.07 * max(a, b)):
            segs[k:k + 2] = [[segs[k][0], segs[k + 1][1], segs[k][2] + segs[k + 1][2]]]
        else:
            k += 1
    if len(segs) < 2:
        return None

    out = []
    for i, (a, b, _) in enumerate(segs):
        s0, s1 = a * BIN, (b * BIN if i < len(segs) - 1 else len(raw))
        mv = [j for j in range(s0, s1) if moving[j]]
        if not mv:
            continue
        w = _mean(pw[j] for j in mv)
        hrs = [hr[j] for j in mv if hr and hr[j]] if hr else []
        cads = [cad[j] for j in mv if cad and cad[j]] if cad else []
        out.append({
            "start_s": s0, "secs": s1 - s0, "avg_w": round(w) if w else 0,
            "pct_ftp": round(w / ftp * 100) if w and ftp else None, "zone": _zone(w, ftp),
            "avg_hr": round(sum(hrs) / len(hrs)) if hrs else None, "max_hr": round(max(hrs)) if hrs else None,
            "avg_cad": round(sum(cads) / len(cads)) if cads else None,
        })
    return out if len(out) >= 2 else None


# ── prescribed steps ─────────────────────────────────────────────────────────

def plan_session(conn: sqlite3.Connection, activity_id: str):
    try:
        return conn.execute("SELECT * FROM plan_sessions WHERE completed_activity_id=? ORDER BY id LIMIT 1",
                            (activity_id,)).fetchone()
    except sqlite3.OperationalError:
        return None


def plan_steps(session) -> list[dict] | None:
    """The session's steps as pushed, one row per work / recovery bout."""
    if session is None or session["discipline"] not in ("cycling", "running") or not session["structure_json"]:
        return None
    from domains.health.garmin.workout_push import FTP_PCT, trimmed_structure
    try:
        structure, _ = trimmed_structure(dict(session))
    except Exception:
        return None
    flat = []
    for st in structure:
        kind = st.get("kind")
        if kind == "steady" and st.get("duration_min"):
            flat.append({"label": st.get("label") or "Steady", "secs": round(st["duration_min"] * 60),
                         "zone": st.get("zone") or "Z2", "work": (st.get("zone") or "Z2") in ("Z3", "Z4", "Z5")})
        elif kind == "intervals" and st.get("work_min"):
            reps = int(st.get("reps") or 1)
            for r in range(reps):
                flat.append({"label": f"{st.get('label') or 'Work'}", "rep": r + 1, "reps": reps,
                             "secs": round(st["work_min"] * 60), "zone": st.get("work_zone") or "Z4", "work": True})
                if st.get("rest_min"):
                    flat.append({"label": "Recovery", "secs": round(st["rest_min"] * 60),
                                 "zone": st.get("rest_zone") or "Z1", "work": False})
    for f in flat:
        lo, hi = FTP_PCT.get(f["zone"], FTP_PCT["Z2"])
        f["pct_lo"], f["pct_hi"] = lo, hi
    return flat or None


def _offset(flat: list[dict], pw: list, moving: list, ftp: float) -> int:
    """Slide the plan up to ±5 min so its power steps sit on the recording's."""
    target = []
    for f in flat:
        target += [ftp * (f["pct_lo"] + f["pct_hi"]) / 200] * f["secs"]
    tb = [sum(target[i:i + BIN]) / BIN for i in range(0, len(target) - BIN + 1, BIN)]
    raw = [(p or 0) if m else 0 for p, m in zip(pw, moving)]
    ab = [sum(raw[i:i + BIN]) / BIN for i in range(0, len(raw) - BIN + 1, BIN)]

    def cost(off):            # mean gap over the overlap, in bins
        pairs = [(tb[i], ab[i + off]) for i in range(len(tb)) if 0 <= i + off < len(ab)]
        if len(pairs) < 0.5 * min(len(tb), len(ab)):
            return float("inf")
        return sum(abs(t - a) for t, a in pairs) / len(pairs)

    base = cost(0)
    best = min(range(-30, 31), key=lambda o: (cost(o), abs(o)))
    return best * BIN if cost(best) < 0.9 * base else 0


def steps(flat: list[dict], s1: dict, moving: list, ftp: float | None, sport: str) -> dict | None:
    """Each prescribed step with what happened in its window."""
    pw, hr, cad, spd = s1.get("pw"), s1.get("hr"), s1.get("cad"), s1.get("spd")
    n = len(moving)
    has_pw = bool(pw) and any(pw)
    off = _offset(flat, pw, moving, ftp) if has_pw and ftp and sport == "ride" else 0
    t, rows = off, []
    for f in flat:
        a, b = t, t + f["secs"]
        t = b
        idx = [i for i in range(max(0, a), min(n, b)) if moving[i]]
        trim = 5 if f["secs"] > 90 else 0                   # the trainer's ramp in/out
        core = [i for i in idx if a + trim <= i < b - trim] or idx
        done = len(idx)
        row = {**{k: f[k] for k in ("label", "zone", "work", "secs") if k in f},
               "rep": f.get("rep"), "reps": f.get("reps"), "start_s": a, "done_s": done,
               "status": "done" if done >= 0.9 * f["secs"] else "partial" if done >= max(30, 0.15 * f["secs"]) else "skipped"}
        if ftp and sport == "ride":
            row["target_lo"], row["target_hi"] = round(ftp * f["pct_lo"] / 100), round(ftp * f["pct_hi"] / 100)
        if core and row["status"] != "skipped":
            if has_pw:
                w = _mean(pw[i] for i in core)
                row["avg_w"] = round(w) if w else None
                if w and ftp:
                    row["pct_ftp"] = round(w / ftp * 100)
            hrs = [hr[i] for i in core if hr and hr[i]] if hr else []
            if hrs:
                row["avg_hr"], row["max_hr"] = round(sum(hrs) / len(hrs)), round(max(hrs))
            cads = [cad[i] for i in core if cad and cad[i]] if cad else []
            if cads:
                row["avg_cad"] = round(sum(cads) / len(cads))
            if sport == "run" and spd:
                v = _mean(spd[i] for i in core if spd[i])
                row["pace_s_km"] = round(1000 / v) if v and v > 0.5 else None
            if row.get("avg_w") and row.get("target_lo"):
                lo, hi = row["target_lo"], row["target_hi"]
                w = row["avg_w"]
                row["verdict"] = "on" if lo * 0.98 <= w <= hi * 1.02 else "below" if w < lo else "above"
        rows.append(row)

    work = [r for r in rows if r["work"] and r["status"] != "skipped" and r.get("avg_w")]
    secs = sum(r["done_s"] for r in work)
    summary = None
    if work and secs:
        w = sum(r["avg_w"] * r["done_s"] for r in work) / secs
        lo = sum(r["target_lo"] * r["done_s"] for r in work) / secs if all(r.get("target_lo") for r in work) else None
        hi = sum(r["target_hi"] * r["done_s"] for r in work) / secs if all(r.get("target_hi") for r in work) else None
        hrs = [r["avg_hr"] for r in work if r.get("avg_hr")]
        summary = {"avg_w": round(w), "target_lo": round(lo) if lo else None, "target_hi": round(hi) if hi else None,
                   "secs": secs, "avg_hr": round(sum(hrs) / len(hrs)) if hrs else None,
                   "pct_ftp": round(w / ftp * 100) if ftp else None,
                   "verdict": None if not lo else "on" if lo * 0.98 <= w <= hi * 1.02 else "below" if w < lo else "above"}
    planned_work = [r for r in rows if r["work"]]
    return {
        "offset_s": off, "rows": rows,
        "planned_s": sum(r["secs"] for r in rows), "work": summary,
        "work_done": sum(1 for r in planned_work if r["status"] == "done"), "work_planned": len(planned_work),
        "skipped": [r["label"] for r in rows if r["status"] == "skipped"],
    }


def signature(session) -> str:
    """What the steps depend on — part of the analysis cache key."""
    if session is None:
        return "-"
    import hashlib
    s = f"{session['structure_json']}|{session['duration_min']}|{session['effective_duration_min']}|{session['session_type']}"
    return hashlib.sha1(s.encode()).hexdigest()[:10]
