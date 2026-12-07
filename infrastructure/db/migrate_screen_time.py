"""
Idempotent migration: create screen_time and screen_app_usage tables.
Safe to re-run. Run once on Pi before first sync.

Usage:
    python -m infrastructure.db.migrate_screen_time
    # or directly:
    python infrastructure/db/migrate_screen_time.py
"""

import sqlite3
from pathlib import Path

ROOT = Path(__file__).parents[2]
DB_PATH = ROOT / "infrastructure" / "db" / "daybook.db"


def run() -> None:
    conn = sqlite3.connect(DB_PATH)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS screen_time (
            date            TEXT PRIMARY KEY,
            total_minutes   REAL,
            unlocks         INTEGER,
            top_app         TEXT,
            top_app_name    TEXT,
            top_app_minutes REAL,
            raw_payload     TEXT,
            synced_at       TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS screen_app_usage (
            date        TEXT NOT NULL,
            bundle_id   TEXT NOT NULL,
            app_name    TEXT,
            minutes     REAL,
            PRIMARY KEY (date, bundle_id)
        )
    """)
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_screen_app_date ON screen_app_usage(date)"
    )
    ensure_extras(conn)
    conn.commit()
    conn.close()
    print("Done: screen_time and screen_app_usage tables ready.")


def _cols(conn: sqlite3.Connection, table: str) -> set[str]:
    return {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}


def ensure_extras(conn: sqlite3.Connection) -> None:
    """Screenshot import: categories, notifications, app classes and each day's class split."""
    have = _cols(conn, "screen_time")
    for col, typ in (("notifications", "INTEGER"), ("source", "TEXT"), ("productive_minutes", "REAL"),
                     ("neutral_minutes", "REAL"), ("distracting_minutes", "REAL"), ("unsorted_minutes", "REAL")):
        if col not in have:
            conn.execute(f"ALTER TABLE screen_time ADD COLUMN {col} {typ}")
    have = _cols(conn, "screen_app_usage")
    for col in ("kind", "class_key"):
        if col not in have:
            conn.execute(f"ALTER TABLE screen_app_usage ADD COLUMN {col} TEXT")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS screen_category_usage (
            date      TEXT NOT NULL,
            category  TEXT NOT NULL,
            minutes   REAL,
            PRIMARY KEY (date, category)
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS screen_app_class (
            class_key  TEXT PRIMARY KEY,
            class      TEXT NOT NULL CHECK (class IN ('productive', 'neutral', 'distracting')),
            updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
        )
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_screen_app_key ON screen_app_usage(class_key)")
    # Rows from before classes (the Mac collector): give them a key and split their days once.
    missing = conn.execute("SELECT DISTINCT bundle_id, app_name FROM screen_app_usage WHERE class_key IS NULL").fetchall()
    if missing:
        from domains.screen_time.screenshot import class_key
        for bundle, name in missing:
            key = class_key(name or bundle.split(".")[-1].split(":")[-1])
            conn.execute("UPDATE screen_app_usage SET class_key = ?, kind = COALESCE(kind, 'app') "
                         "WHERE bundle_id = ? AND class_key IS NULL", (key, bundle))
    drop_daybook(conn)
    # Cheap (one pass over the days with apps): keeps every day's split in step with the rules.
    from domains.screen_time.classes import resplit
    resplit(conn)


def drop_daybook(conn) -> int:
    """Days saved with Daybook's own web app in them (iOS counted it through the night): the row goes and
    its minutes come off the total and "Other". Idempotent — the row is gone after the first pass."""
    from domains.screen_time.screenshot import is_daybook, without_daybook
    rows = conn.execute("SELECT date, bundle_id, app_name, minutes FROM screen_app_usage").fetchall()
    days = sorted({r[0] for r in rows if is_daybook(r[2] or r[1].split(":", 1)[-1])})
    for d in days:
        apps = [{"id": r[1], "name": r[2] or r[1].split(":", 1)[-1], "minutes": r[3] or 0} for r in rows if r[0] == d]
        cats = [{"name": c, "minutes": m} for c, m in
                conn.execute("SELECT category, minutes FROM screen_category_usage WHERE date = ?", (d,))]
        st = conn.execute("SELECT total_minutes FROM screen_time WHERE date = ?", (d,)).fetchone()
        total, cats_after, kept, _ = without_daybook(st[0] if st else None, cats, apps)
        keep = {a["id"] for a in kept}
        for a in apps:
            if a["id"] not in keep:
                conn.execute("DELETE FROM screen_app_usage WHERE date = ? AND bundle_id = ?", (d, a["id"]))
        conn.execute("UPDATE screen_time SET total_minutes = ? WHERE date = ?", (total, d))
        conn.execute("DELETE FROM screen_category_usage WHERE date = ?", (d,))
        conn.executemany("INSERT INTO screen_category_usage (date, category, minutes) VALUES (?, ?, ?)",
                         [(d, c["name"], c["minutes"]) for c in cats_after])
        top = max(kept, key=lambda a: a["minutes"], default=None)
        conn.execute("UPDATE screen_time SET top_app = ?, top_app_name = ?, top_app_minutes = ? WHERE date = ?",
                     (top["id"] if top else None, top["name"] if top else None, top["minutes"] if top else None, d))
    return len(days)


if __name__ == "__main__":
    run()
