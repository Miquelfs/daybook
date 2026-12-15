"""Mac → Pi without ever copying a DB file: export JSONL on the Mac, upsert it on the Pi.

The Pi is the source of truth (CLAUDE.md): heavy work (the history backfill now, Stockfish over every
game in D2, bulk puzzle building in D3) runs on the Mac and arrives here as rows.

  * Only IMPORTABLE tables travel. Everything you do in the app (PI_ONLY: puzzle progress, reviews,
    flags, pre-game checks, logs, plan, reports) is never exported and an import naming one is refused
    before a single row is written.
  * Upsert only: nothing is ever deleted, and a row is rewritten only if it differs — importing the
    same files twice reports 0 changed.
  * Columns the Pi works out itself (a game's local date and session) are never exported; they are
    recomputed after the import. Puzzle ids are local: puzzles travel by (url, ply).

    python -m domains.chess.transfer export --out data/chess_export       # Mac (make chess-export)
    python -m domains.chess.transfer import data/chess_import             # Pi  (make chess-push)
"""

from __future__ import annotations

import argparse
import json
import socket
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from domains.chess import derive
from domains.chess.db import connect, init
from domains.chess.store import columns, upsert
from domains.chess.sync import SOURCE_EXCLUDE

FORMAT = 1

# table → (key, columns never exported)
IMPORTABLE: dict[str, tuple[list[str], set[str]]] = {
    "accounts": (["username"], set()),
    "games": (["url"], SOURCE_EXCLUDE | {"fetched_at"}),
    "analysis_runs": (["run_key"], set()),
    "moves": (["url", "ply", "run_key"], set()),
    "game_metrics": (["url", "run_key"], set()),
    "puzzles": (["url", "ply"], {"id", "retired"}),   # ids are local; retiring happens on the Pi
    "puzzle_candidates_done": (["url", "ply"], set()),
}
PI_ONLY = {"chess_ticks", "puzzle_state", "puzzle_reviews", "puzzle_flags", "reviews", "gate_checks", "daily_log",
           "lichess_puzzle_activity", "plan_quarters", "plan_weeks", "weekly_reports",
           "rating_snapshots", "fetched_months", "eval_cache"}


class ImportRefused(ValueError):
    pass


def export_cols(con: sqlite3.Connection, table: str) -> list[str]:
    return [c for c in columns(con, table) if c not in IMPORTABLE[table][1]]


def export(con: sqlite3.Connection, out: Path | str, tables: list[str] | None = None) -> dict[str, int]:
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    counts = {}
    for table in tables or list(IMPORTABLE):
        key, _ = IMPORTABLE[table]
        cols = export_cols(con, table)
        rows = con.execute(f'SELECT {", ".join(cols)} FROM "{table}" ORDER BY {", ".join(key)}').fetchall()
        meta = {"_meta": {"format": FORMAT, "table": table, "columns": cols, "rows": len(rows),
                          "host": socket.gethostname(),
                          "exported_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}}
        with open(out / f"{table}.jsonl", "w") as f:
            f.write(json.dumps(meta) + "\n")
            for r in rows:
                f.write(json.dumps(dict(zip(cols, r)), ensure_ascii=False) + "\n")
        counts[table] = len(rows)
    return counts


def _read(path: Path) -> tuple[dict, list[dict]]:
    with open(path) as f:
        lines = [json.loads(line) for line in f if line.strip()]
    if not lines or "_meta" not in lines[0]:
        raise ImportRefused(f"{path.name}: not a chess export (no _meta line)")
    return lines[0]["_meta"], lines[1:]


def import_dir(con: sqlite3.Connection, src: Path | str, daybook=derive.DAYBOOK_PATH) -> dict[str, int]:
    """Check every file first, then upsert all of them in one transaction. Returns changed rows per table."""
    init(con)
    files = sorted(Path(src).glob("*.jsonl"))
    if not files:
        raise ImportRefused(f"no .jsonl files in {src}")
    batches = []
    for path in files:
        meta, rows = _read(path)
        table = meta.get("table")
        if meta.get("format") != FORMAT:
            raise ImportRefused(f"{path.name}: format {meta.get('format')}, this Daybook reads {FORMAT}")
        if table not in IMPORTABLE:
            why = "lives only on the Pi" if table in PI_ONLY else "is not importable"
            raise ImportRefused(f"{path.name}: table {table!r} {why} — nothing imported")
        known = set(export_cols(con, table))
        sent = set(meta.get("columns") or [])
        if sent - known:
            raise ImportRefused(f"{path.name}: unknown columns {sorted(sent - known)} — deploy the code first")
        missing = [k for k in IMPORTABLE[table][0] if k not in sent]
        if missing:
            raise ImportRefused(f"{path.name}: key columns missing {missing}")
        batches.append((table, [c for c in export_cols(con, table) if c in sent], rows))

    order = list(IMPORTABLE)
    changed: dict[str, int] = {}
    try:
        for table, cols, rows in sorted(batches, key=lambda b: order.index(b[0])):
            changed[table] = upsert(con, table, IMPORTABLE[table][0], cols, rows)
        if "games" in changed:
            con.execute("UPDATE games SET fetched_at = ? WHERE fetched_at IS NULL",
                        (datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),))
        con.commit()
    except Exception:
        con.rollback()
        raise
    changed["derived"] = derive.refresh(con, daybook)
    return changed


def main() -> None:
    p = argparse.ArgumentParser(description="chess.db JSONL export (Mac) / import (Pi)")
    sub = p.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("export")
    e.add_argument("--out", default="data/chess_export")
    i = sub.add_parser("import")
    i.add_argument("src")
    a = p.parse_args()
    con = connect()
    try:
        if a.cmd == "export":
            init(con)
            for t, n in export(con, a.out).items():
                print(f"{t:<24} {n:6d} rows")
            print(f"→ {Path(a.out).resolve()}")
        else:
            for t, n in import_dir(con, a.src).items():
                print(f"{t:<24} {n:6d} changed")
    finally:
        con.close()


if __name__ == "__main__":
    main()
