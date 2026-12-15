"""chess.db: its own SQLite file (like money.db) — moves and the eval cache are large and churn.

CHESS_DB overrides the path (the Mac's backfill and the tests use their own file).
"""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PATH = ROOT / "infrastructure" / "db" / "chess.db"
SCHEMA_PATH = ROOT / "infrastructure" / "db" / "chess_schema.sql"
DAYBOOK_PATH = ROOT / "infrastructure" / "db" / "daybook.db"

ACCOUNTS = [("miqf", 1, "current"), ("miquelfarre", 0, "2015, no access — history only")]


def db_path() -> Path:
    return Path(os.environ.get("CHESS_DB") or DEFAULT_PATH)


def connect(path: Path | str | None = None) -> sqlite3.Connection:
    # check_same_thread=False: FastAPI may run a request's setup/teardown on different threads;
    # each connection is still used by one request at a time.
    con = sqlite3.connect(str(path or db_path()), check_same_thread=False, timeout=30)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode = WAL")
    return con


# Additive changes to tables that already exist on the Pi (each ignored once applied).
ALTERS = [
    "ALTER TABLE puzzles ADD COLUMN analysis TEXT",   # every legal move at the start position (JSON)
    "ALTER TABLE lichess_puzzle_activity ADD COLUMN themes TEXT",       # JSON
    "ALTER TABLE lichess_puzzle_activity ADD COLUMN local_date TEXT",
    "ALTER TABLE daily_log ADD COLUMN puzzles_left INTEGER",           # my puzzles left in the day's queue
    "CREATE INDEX IF NOT EXISTS lichess_puzzle_day ON lichess_puzzle_activity (local_date)",
]


def init(con: sqlite3.Connection) -> None:
    """Create every table (idempotent), apply ALTERS, seed the two accounts."""
    con.executescript(SCHEMA_PATH.read_text())
    for stmt in ALTERS:
        try:
            con.execute(stmt)
        except sqlite3.OperationalError:
            pass  # already there
    con.executemany("INSERT OR IGNORE INTO accounts (username, is_current, note) VALUES (?,?,?)", ACCOUNTS)
    con.commit()


def init_chess_db(path: Path | str | None = None) -> None:
    con = connect(path)
    try:
        init(con)
    finally:
        con.close()


def get_chess_db():
    """FastAPI dependency: one chess.db connection per request."""
    con = connect()
    try:
        yield con
    finally:
        con.close()
