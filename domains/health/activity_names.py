"""Your names for activities — kept apart from the row, because a Garmin resync replaces the whole row.

`activity_names` holds your name and the one the activity came with; the name is also written onto
`activities.name`, so every page reads it unchanged. `reapply()` (API startup, after each Garmin sync)
puts your names back on rows a resync overwrote.
"""

from __future__ import annotations

import sqlite3


def ensure(conn: sqlite3.Connection) -> None:
    conn.execute("""CREATE TABLE IF NOT EXISTS activity_names (
        activity_id TEXT PRIMARY KEY,
        name        TEXT NOT NULL,
        original    TEXT,
        updated_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
    )""")


def original(conn: sqlite3.Connection, activity_id: str) -> str | None:
    """The name it came with, when you renamed it (else None)."""
    ensure(conn)
    r = conn.execute("SELECT original FROM activity_names WHERE activity_id=?", (activity_id,)).fetchone()
    return (r[0] or "") if r else None


def rename(conn: sqlite3.Connection, activity_id: str, name: str | None) -> str | None:
    """Set your name; empty → back to the original. Returns the name now on the activity. Commits."""
    ensure(conn)
    row = conn.execute("SELECT name FROM activities WHERE id=?", (activity_id,)).fetchone()
    if row is None:
        raise KeyError(activity_id)
    kept = conn.execute("SELECT original FROM activity_names WHERE activity_id=?", (activity_id,)).fetchone()
    first = kept[0] if kept else row[0]
    name = (name or "").strip()
    if not name or name == first:
        conn.execute("DELETE FROM activity_names WHERE activity_id=?", (activity_id,))
        new = first
    else:
        conn.execute("""INSERT INTO activity_names (activity_id, name, original) VALUES (?,?,?)
                        ON CONFLICT(activity_id) DO UPDATE SET name=excluded.name,
                          updated_at=strftime('%Y-%m-%dT%H:%M:%SZ','now')""", (activity_id, name, first))
        new = name
    conn.execute("UPDATE activities SET name=? WHERE id=?", (new, activity_id))
    conn.commit()
    return new


def reapply(conn: sqlite3.Connection) -> int:
    """Your names back onto rows a resync overwrote (keeping what the source calls it now as the original)."""
    ensure(conn)
    stale = conn.execute("""SELECT n.activity_id, a.name FROM activity_names n JOIN activities a ON a.id = n.activity_id
                            WHERE COALESCE(a.name, '') <> n.name""").fetchall()
    for aid, source_name in stale:
        conn.execute("UPDATE activity_names SET original=? WHERE activity_id=?", (source_name, aid))
        conn.execute("UPDATE activities SET name=(SELECT name FROM activity_names WHERE activity_id=?) WHERE id=?", (aid, aid))
    conn.commit()
    return len(stale)
