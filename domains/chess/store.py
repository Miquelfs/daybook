"""Insert-or-update that only touches rows that actually differ, and says how many did.

Used by the chess.com sync and the Mac → Pi import alike, so running either twice changes nothing.
"""

from __future__ import annotations

import sqlite3
from typing import Iterable, Sequence


def columns(con: sqlite3.Connection, table: str) -> list[str]:
    return [r[1] for r in con.execute(f'PRAGMA table_info("{table}")')]


def upsert(con: sqlite3.Connection, table: str, key: Sequence[str], cols: Sequence[str],
           rows: Iterable[dict]) -> int:
    """Rows are dicts with at least `cols`. Returns how many rows were inserted or changed."""
    cols = list(cols)
    rest = [c for c in cols if c not in key]
    q = lambda c: f'"{c}"'  # noqa: E731
    sql = (f'INSERT INTO "{table}" ({", ".join(map(q, cols))}) VALUES ({", ".join("?" * len(cols))}) '
           f'ON CONFLICT ({", ".join(map(q, key))}) ')
    if rest:
        sql += (f'DO UPDATE SET {", ".join(f"{q(c)} = excluded.{q(c)}" for c in rest)} '
                f'WHERE {" OR ".join(f"{table}.{q(c)} IS NOT excluded.{q(c)}" for c in rest)}')
    else:
        sql += "DO NOTHING"
    changed = 0
    for r in rows:
        changed += con.execute(sql, [r.get(c) for c in cols]).rowcount
    return changed
