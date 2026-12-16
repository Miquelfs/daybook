"""
Which recent days still miss their evening.

The watch uploads through the phone, often only once the phone is picked up in the morning, so a
fixed "re-sync yesterday before 08:00" ran before the evening had reached Garmin and the day stayed
short for good (the regular syncs skip a day that already has rows). Instead every hourly run
re-fetches the last few finished days whose stored series stops before END — until the evening is
in, or the day is older than that window (a watch left off overnight never fills it).
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

END = "23:30"


def short_days(conn: sqlite3.Connection, table: str, days: int = 2, today: date | None = None) -> list[str]:
    """Finished days (yesterday back to `days` ago) whose `table` series ends before END or is missing."""
    today = today or date.today()
    out = []
    for i in range(days, 0, -1):
        d = (today - timedelta(days=i)).isoformat()
        last = conn.execute(f"SELECT MAX(time) FROM {table} WHERE date=?", (d,)).fetchone()[0]
        if last is None or last < END:
            out.append(d)
    return out
