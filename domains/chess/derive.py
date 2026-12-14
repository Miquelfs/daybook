"""What the Pi works out from the games itself, after every sync and import (never exported):

  local_date / tz_source — the game's day on your clock: that day's `days.timezone_offset`
                           (you travel) else Europe/Madrid;
  sessions               — games that start ≤ 15 min after the previous one ended are one session:
                           session_start, session_pos (1 = first), gap_s, loss_streak (losses in a
                           row in the session before this game). Daily (correspondence) games are
                           left out. This is the data the pre-game check and the composure streak read.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from domains.chess.db import DAYBOOK_PATH

HOME_TZ = "Europe/Madrid"
SESSION_GAP_S = 15 * 60


def _utc(iso: str) -> datetime:
    return datetime.strptime(iso, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def day_offsets(daybook: Path | str | None = DAYBOOK_PATH) -> dict[str, int]:
    """date → minutes from UTC, for the days Daybook knows where you were."""
    if daybook is None or not Path(daybook).exists() or Path(daybook).stat().st_size == 0:
        return {}
    try:
        con = sqlite3.connect(f"file:{daybook}?mode=ro", uri=True, timeout=10)
        try:
            return {d: int(o) for d, o in con.execute(
                "SELECT date, timezone_offset FROM days WHERE timezone_offset IS NOT NULL")}
        finally:
            con.close()
    except sqlite3.Error:
        return {}


def local_date(when_utc: str, offsets: dict[str, int], home: str = HOME_TZ) -> tuple[str, str]:
    """(YYYY-MM-DD, 'day' | 'home') for a UTC instant.

    A day's offset fits if the instant shifted by it lands on that same day (a night in New York is
    already "tomorrow" in UTC); else the nearest known day's offset; else Europe/Madrid."""
    t = _utc(when_utc)
    near = [(t.date() + timedelta(days=k)).isoformat() for k in (0, -1, 1)]
    for key in near:
        if key in offsets and (t + timedelta(minutes=offsets[key])).date().isoformat() == key:
            return key, "day"
    for key in near:
        if key in offsets:
            return (t + timedelta(minutes=offsets[key])).date().isoformat(), "day"
    return t.astimezone(ZoneInfo(home)).date().isoformat(), "home"


def sessions(games: list[dict]) -> dict[str, tuple]:
    """url → (session_start, session_pos, gap_s, loss_streak) for timed games, in start order."""
    timed = sorted((g for g in games if g.get("start_utc") and g.get("duration_s") is not None),
                   key=lambda g: (g["start_utc"], g["url"]))
    out: dict[str, tuple] = {}
    prev_end: datetime | None = None
    start = pos = streak = None
    for g in timed:
        s = _utc(g["start_utc"])
        gap = int((s - prev_end).total_seconds()) if prev_end is not None else None
        if gap is None or gap > SESSION_GAP_S:
            start, pos, streak = g["start_utc"], 1, 0
        else:
            pos += 1
        out[g["url"]] = (start, pos, gap, streak)
        streak = streak + 1 if g["result"] == "loss" else 0
        end = s + timedelta(seconds=g["duration_s"])
        prev_end = end if prev_end is None or end > prev_end else prev_end
    return out


def refresh(con: sqlite3.Connection, daybook: Path | str | None = DAYBOOK_PATH) -> int:
    """Recompute the derived columns; writes only rows that changed. Returns that count."""
    offsets = day_offsets(daybook)
    rows = [dict(r) for r in con.execute(
        "SELECT url, start_utc, end_utc, duration_s, result, local_date, tz_source, session_start, "
        "session_pos, gap_s, loss_streak FROM games")]
    sess = sessions(rows)
    changed = 0
    for g in rows:
        day, src = local_date(g["start_utc"] or g["end_utc"], offsets)
        new = (day, src, *sess.get(g["url"], (None, None, None, None)))
        old = (g["local_date"], g["tz_source"], g["session_start"], g["session_pos"], g["gap_s"], g["loss_streak"])
        if new != old:
            con.execute("UPDATE games SET local_date=?, tz_source=?, session_start=?, session_pos=?, gap_s=?, "
                        "loss_streak=? WHERE url=?", (*new, g["url"]))
            changed += 1
    con.commit()
    return changed
