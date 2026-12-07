"""
Palma Marathon — 17 Oct 2027 · goal sub-3:15 (4:37/km) · 25 weeks, from the Monday after the
Mallorca 312 (Sat 24 Apr 2027).

Where it starts: two marathons in 3:45 without structure; Palma half 2026-03-22 in 1:40 at
179 bpm (threshold ~4:35/km, ~181 bpm); a big bike engine from the 312 block, but legs that
have run 20–30 km a week. 3:15 asks for a ~1:33 half — about 7 % faster than now. The engine
is there; what has to be built is running economy, threshold pace and tissue that takes
70+ km a week. So:

  • Mostly easy, really easy: easy and long runs by HEART RATE in the new run Z2 (80–85 % of
    threshold, or up to the aerobic threshold the drift test measured) — ~80 % of the time.
  • Two quality touches a week at most: threshold (cruise intervals, Z4 by pace from the run
    threshold, so it moves as the tests move it) or VO2 early, marathon pace (MP) later.
  • MP is the GOAL pace, fixed: {pace:s:277} = 4:37/km — not derived from today's threshold.
  • Volume ~25 → ~70–75 km/week (peak wk 22), long run 60 → 170 min (~34 km), recovery
    weeks 6, 12, 16. The bike stays as optional easy cross-training (aerobic volume without
    impact), the gym 2× → 1× (calves, single leg, hips: what fails in the last 10 km).
  • Checkpoints: drift test wk 3 and 14 (aerobic threshold), 10 km TT wk 8 and the half
    marathon tune-up wk 19 (both read with the run_race benchmark → threshold pace + HR).
    The half decides the race goal: ≤ 1:33 → 3:15, 1:34–1:36 → ~3:20, slower → 3:25.
  • Taper wk 23–25: volume 75 % → 60 % → race week, MP kept sharp.
  • Mallorca in July–August: run early; in heat the HR cap holds and the pace drops — that's right.

Weekday-free like the 312 plan: roles (long / key / easy / gym) and the reflow places them
around the roster.
"""

from domains.training.b_race import goal_token
from domains.training.run_tests import drift_session

GOAL_TIME = "3:15"
GOAL_PACE_S = 277                       # 3:15:00 / 42.195 km = 4:37.3/km
MP = goal_token(GOAL_PACE_S)


def _steady(label, minutes, zone, cue=None):
    s = {"kind": "steady", "label": label, "duration_min": minutes, "zone": zone}
    if cue:
        s["cue"] = cue
    return s


def _intervals(label, reps, work_min, rest_min, work_zone, rest_zone="Z1", cue=None):
    s = {"kind": "intervals", "label": label, "reps": reps, "work_min": work_min,
         "rest_min": rest_min, "work_zone": work_zone, "rest_zone": rest_zone}
    if cue:
        s["cue"] = cue
    return s


def _sess(type_, duration, zone, structure, role, optional=False):
    d = {"type": type_, "duration": duration, "intensity_zone": zone, "structure": structure, "role": role}
    if optional:
        d["optional"] = True
    return d


# ── sessions ─────────────────────────────────────────────────────────────────

def easy(mins, strides=False, optional=False):
    st = [_steady("Easy run", mins - (6 if strides else 0), "Z2",
                  "By heart rate, not pace — conversational, could breathe through the nose")]
    if strides:
        st.append(_intervals("6× 20s strides", 6, 1, 0, "Z5", cue="Fast and relaxed, full recovery walking back"))
    return _sess("Running - Easy Run", mins, "Z2", st, role="easy", optional=optional)


def recovery(mins, optional=True):
    return _sess("Running - Recovery Run", mins, "Z1", [
        _steady("Recovery jog", mins, "Z1", "Slower than feels necessary")], role="easy", optional=optional)


def long_run(mins, mp_min=0, cue=None):
    """Long run in Z2; with mp_min the last part at marathon pace (then a short easy finish)."""
    body = mins - 10 - (mp_min + 5 if mp_min else 0)
    fuel = "Practise race fuel: a gel every 30–35 min from minute 40" if mins >= 100 else "Water"
    st = [_steady("Warm-up", 10, "Z1"),
          _steady("Long run", body, "Z2", cue or f"Z2 by heart rate. {fuel}")]
    if mp_min:
        st.append(_steady(f"{mp_min} min @ marathon pace", mp_min, "Z3",
                          f"{MP} — goal pace on tired legs, smooth, not a race"))
        st.append(_steady("Easy finish", 5, "Z1"))
    return _sess("Running - Long Run", mins, "Z2", st, role="long")


def long_mp_blocks(mins, blocks, block_min, cue):
    """The key marathon session: blocks at MP inside a long run, easy between."""
    gap = 10
    easy_min = mins - 10 - blocks * block_min - (blocks - 1) * gap - 10
    st = [_steady("Warm-up", 10, "Z1"), _steady("Easy", easy_min, "Z2", "Z2 by heart rate")]
    for i in range(blocks):
        st.append(_steady(f"MP block {i + 1}", block_min, "Z3", f"{MP} — even, relaxed, fuel as on race day"))
        if i < blocks - 1:
            st.append(_steady("Easy", gap, "Z2"))
    st.append(_steady("Cool-down", 10, "Z1"))
    return _sess("Running - Long Run (marathon pace)", mins, "Z3", st, role="long")


def threshold(reps, work, rest=2, mins=None):
    mins = mins or 15 + reps * (work + rest) + 10
    return _sess("Running - Threshold", mins, "Z4", [
        _steady("Warm-up", 15, "Z1", "Easy + 4 strides"),
        _intervals(f"{reps}× {work}min threshold", reps, work, rest, "Z4", "Z1",
                   "Comfortably hard — a pace you could hold ~1h. Even splits, don't race the reps"),
        _steady("Cool-down", 10, "Z1"),
    ], role="key")


def vo2(reps, work, mins=None):
    mins = mins or 20 + reps * work * 2 + 10
    return _sess("Running - Intervals", mins, "Z5", [
        _steady("Warm-up", 20, "Z1", "Easy + 4 strides"),
        _intervals(f"{reps}× {work}min VO2", reps, work, work, "Z5", "Z1", "Hard but controlled, equal jog recovery"),
        _steady("Cool-down", 10, "Z1"),
    ], role="key")


def hills(reps, work_s, mins):
    return _sess("Running - Hill Repeats", mins, "Z5", [
        _steady("Warm-up", 20, "Z1"),
        _intervals(f"{reps}× {work_s}s uphill", reps, 1, 2, "Z5", "Z1",
                   f"{work_s}s strong up a 5–8 % hill, tall posture, quick feet; jog/walk down"),
        _steady("Easy to finish", mins - 20 - reps * 3, "Z2"),
    ], role="key")


def mp_session(reps, work, mins=None):
    mins = mins or 15 + reps * (work + 3) + 10
    return _sess("Running - Marathon Pace", mins, "Z3", [
        _steady("Warm-up", 15, "Z1"),
        _intervals(f"{reps}× {work}min @ marathon pace", reps, work, 3, "Z3", "Z1", f"{MP} — lock the rhythm"),
        _steady("Cool-down", 10, "Z1"),
    ], role="key")


def tt_10k():
    return _sess("Test - Run 10 km time trial", 75, "Z4", [
        _steady("Warm-up", 20, "Z1", "Easy + 4 strides. Flat route or a 10 km race, early morning"),
        _intervals("10 km all-out, even", 1, 45, 0, "Z4", "Z1",
                   "Start at threshold, build from 5 km. Log it: the run_race test sets threshold pace + HR"),
        _steady("Cool-down", 10, "Z1"),
    ], role="key")


def half_tuneup():
    return _sess("Test - Run half marathon tune-up", 125, "Z4", [
        _steady("Warm-up", 15, "Z1", "A half-marathon race if there is one, else a flat solo TT"),
        _intervals("Half marathon", 1, 95, 0, "Z4", "Z1",
                   "Aim 4:25/km (1:33). First 5 km at 4:30, then hold. This decides the marathon goal"),
        _steady("Cool-down", 15, "Z1"),
    ], role="key")


def drift():
    s = drift_session(None)
    return _sess(s["type"], s["duration"], s["intensity_zone"], s["structure"], role="key")


def ride(mins=60, optional=True):
    return _sess("Cycling - Zone 2 Ride", mins, "Z2", [
        _steady("Easy ride", mins, "Z2", "Cross-training: aerobic volume without the pounding")],
        role="easy", optional=optional)


def spin(mins=45):
    return _sess("Cycling - Recovery Spin", mins, "Z1", [
        _steady("Easy spin", mins, "Z1", "Flush the 312 out of the legs")], role="easy")


def gym(heavy=True, optional=False, mins=45):
    main = "3×6 heavy, RPE 8" if heavy else "2×6, RPE 7"
    return _sess("Strength - Gym (runner)", mins, "Z2", [
        {"kind": "exercise", "label": "Warm-up", "duration_min": 6, "cue": "Bike/rower + hips & ankles"},
        {"kind": "exercise", "label": "Rear-foot split squat / step-ups", "duration_min": 10, "cue": main + " per leg"},
        {"kind": "exercise", "label": "Single-leg RDL", "duration_min": 8, "cue": main.replace("6", "8") + " per leg"},
        {"kind": "exercise", "label": "Calf raises — straight + bent knee", "duration_min": 8,
         "cue": "3×12 slow, heavy: the calves and Achilles carry the last 10 km"},
        {"kind": "exercise", "label": "Pogo hops + skips", "duration_min": 5, "cue": "2×20 s — stiffness, economy"},
        {"kind": "exercise", "label": "Core: side plank, dead bug, Copenhagen", "duration_min": 8, "cue": "3 rounds"},
    ], role="gym", optional=optional)


# ── the 25 weeks ─────────────────────────────────────────────────────────────

_WEEKS = [
    # === RECOVERY from the 312 (1–2) ===
    [spin(45), easy(25), easy(30, optional=True), ride(60)],
    [easy(35), easy(35, strides=True), ride(75), long_run(60), gym(heavy=False)],

    # === BASE (3–8): frequency, easy volume, hills, a first threshold taste ===
    [drift(), easy(40), easy(40, strides=True), long_run(75), ride(60), gym(heavy=False)],
    [easy(45), hills(8, 45, 50), easy(40, strides=True), long_run(85), ride(60), gym(), gym(optional=True)],
    [easy(50), hills(10, 60, 55), easy(40), easy(40, strides=True), long_run(95), ride(75), gym(), gym(optional=True)],
    [easy(40), easy(40, strides=True), long_run(75), ride(60), gym(heavy=False)],                      # ✦ recovery
    [threshold(3, 8), easy(50), easy(40), easy(45, strides=True), long_run(105), ride(60), gym(), gym(optional=True)],
    [easy(45), easy(40, strides=True), tt_10k(), long_run(80), recovery(30), gym()],                      # 10 km TT

    # === BUILD (9–16): threshold + VO2, long run to 2h30, first MP ===
    [threshold(4, 8), easy(50), easy(45, strides=True), easy(40), long_run(115), ride(60), gym(), gym(optional=True)],
    [vo2(5, 3), easy(55), easy(45), easy(40, strides=True), long_run(120, mp_min=20), ride(60), gym()],
    [threshold(3, 12), easy(55), easy(45, strides=True), easy(45), long_run(130, mp_min=25), ride(60), gym(),
     gym(optional=True)],
    [threshold(2, 10), easy(45), easy(40, strides=True), long_run(90), ride(60)],                         # ✦ recovery
    [vo2(6, 3), easy(55), easy(50), easy(45, strides=True), long_run(140), ride(60), gym()],
    [drift(), threshold(2, 20), easy(50), easy(45, strides=True), long_run(145), gym()],                   # drift re-test
    [mp_session(2, 25), easy(55), easy(50), easy(45, strides=True), long_run(150), ride(60), gym()],
    [threshold(3, 10), easy(45), easy(40, strides=True), long_run(100), recovery(30)],                    # ✦ recovery

    # === SPECIFIC (17–22): marathon pace inside the long run, peak ~70–75 km ===
    [threshold(4, 10), easy(60), easy(50), easy(45, strides=True), long_run(150, mp_min=50), ride(60), gym(heavy=False)],
    [vo2(5, 4), easy(60), easy(50), easy(45, strides=True),
     long_run(160, cue="~32 km easy — race shoes, race breakfast, race gels every 30 min"), gym(heavy=False)],
    [threshold(2, 10), easy(50), easy(45, strides=True), recovery(30), half_tuneup()],                    # half tune-up
    [recovery(40), mp_session(2, 30), easy(55), easy(50, strides=True),
     long_mp_blocks(165, 2, 40, "key session"), gym(heavy=False)],
    [threshold(3, 15), easy(60), easy(50), easy(45, strides=True), long_run(150, mp_min=45), ride(60), gym(heavy=False)],
    [mp_session(3, 23), easy(55), easy(50), easy(45, strides=True),
     long_run(170, cue="Longest run (~34 km), all Z2 — fuel exactly like race day"), gym(heavy=False, optional=True)],

    # === TAPER (23–25) ===
    [threshold(3, 10), easy(50), easy(45, strides=True), easy(40), long_run(120, mp_min=40)],
    [mp_session(2, 15), easy(45), easy(40, strides=True), long_run(85, mp_min=20)],
    [easy(40, strides=True), mp_session(1, 12, mins=40), recovery(20, optional=False)],                  # race Sunday
]

PALMA_MARATHON_TEMPLATE = [
    {"week": i + 1, "sessions": s,
     "phase": "recovery" if i < 2 else "base" if i < 8 else "build" if i < 16 else "specific" if i < 22 else "taper",
     "recovery": i + 1 in (6, 12, 16)}
    for i, s in enumerate(_WEEKS)
]
