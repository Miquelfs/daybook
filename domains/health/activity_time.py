"""
How long an activity took. For riding, running, swimming and walking it's the moving time — stops at a
café or a traffic light aren't training. For court, gym and team sports the whole session is the activity:
Garmin's "moving" time on a tennis match only counts the seconds you were running about, so a 1 h 43 min
match read as 1 h 14 min, and its heart-rate load came out ~30 % short. Those sports store no moving time,
and everything that falls back from moving time to duration then uses the full session.
"""

from __future__ import annotations

import re

ELAPSED = re.compile(
    r"tennis|padel|paddel|pickleball|squash|badminton|racquet|table_tennis|"
    r"strength|weight|gym|yoga|pilates|hiit|crossfit|stop_?watch|fitness_equipment|indoor_cardio|"
    r"soccer|football|basketball|volleyball|handball|hockey|rugby|boxing|martial|climb_indoor|bouldering")


def uses_elapsed(activity_type: str | None) -> bool:
    return bool(ELAPSED.search((activity_type or "").lower()))


def moving_or_none(activity_type: str | None, moving_s) -> int | None:
    """What to store as moving time: None for whole-session sports (and Garmin's 0)."""
    if uses_elapsed(activity_type) or not moving_s:
        return None
    return int(moving_s)


def repair(conn, log=print) -> int:
    """Stored court / gym sessions that still carry Garmin's moving time: clear it, recompute their
    heart-rate load over the whole session, and the training load from the first one. Idempotent —
    once cleared there's nothing left to find."""
    rows = [r for r in conn.execute(
        "SELECT id, date, activity_type, avg_power_watts, avg_heart_rate FROM activities "
        "WHERE moving_time_seconds IS NOT NULL").fetchall() if uses_elapsed(r[2])]
    if not rows:
        return 0
    conn.executemany("UPDATE activities SET moving_time_seconds=NULL WHERE id=?", [(r[0],) for r in rows])
    conn.commit()
    try:
        from domains.health.compute_activity_metrics import compute_for_activity
        for r in rows:
            try:
                compute_for_activity(conn, r[0], r[1], r[2], 0, r[3], r[4], recompute=True)
            except Exception:                        # noqa: BLE001 — no streams / zones: keep going
                pass
        conn.commit()
        from datetime import date, timedelta
        from domains.health.compute_training_load import recompute
        recompute(conn, date.fromisoformat(min(r[1] for r in rows)) - timedelta(days=1))
        conn.commit()
    except Exception as e:                           # noqa: BLE001
        log(f"activity time: load recompute failed: {e}")
    log(f"activity time: {len(rows)} court/gym sessions now count their whole duration")
    return len(rows)


def repair_in_background() -> None:
    from infrastructure.db.connection import get_connection
    conn = get_connection()
    try:
        repair(conn, log=lambda m: print(f"[startup] {m}"))
    finally:
        conn.close()
