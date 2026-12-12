"""Places you add by hand on the day map (+ Add place → POST /locations/manual-visit).

They're stored as a one-point track with `manual = 1`. Beyond the map, they count as a GPS fix
where a missing Overland day would otherwise leave a hole: trip detection reads them for where the
night was spent (trip_detection._observations), and the flight filter never drops them.
"""

import sqlite3


def ensure_column(con: sqlite3.Connection) -> bool:
    """Add tracks.manual if missing. False when there's no tracks table yet."""
    try:
        cols = {r[1] for r in con.execute("PRAGMA table_info(tracks)")}
    except sqlite3.OperationalError:
        return False
    if not cols:
        return False
    if "manual" not in cols:
        con.execute("ALTER TABLE tracks ADD COLUMN manual INTEGER")
        con.commit()
    return True


def has_column(con: sqlite3.Connection) -> bool:
    try:
        return any(r[1] == "manual" for r in con.execute("PRAGMA table_info(tracks)"))
    except sqlite3.OperationalError:
        return False
