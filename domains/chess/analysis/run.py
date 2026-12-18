"""Analyse the rated 10|0 games that have no metrics run yet (SPEC §6.3–6.4) — and my Lichess
rapid/classical games (`lichess_games`), which only feed the puzzles.

    python -m domains.chess.analysis.run                     # Pi, nightly: single engine, stops after 12 min
    python -m domains.chess.analysis.run --workers 4 --all   # Mac backfill (make chess-analyse): every game

A game counts as analysed once it has game_metrics for any `metrics·…` run, so a game the Mac
analysed (imported) is never redone on the Pi. Leftovers roll to the next night.
"""

from __future__ import annotations

import argparse
import sqlite3
import time

from domains.chess.analysis.engine import METRICS, Engine, parallel, run_row
from domains.chess.db import connect, init
from domains.chess.store import columns, upsert  # noqa: F401

TEN = "time_control = '600' AND rules = 'chess' AND rated = 1"
# The Pi only ever looks at games from here on; older history is a Mac job (CHESS_SINCE=… make chess-analyse).
ANALYSE_SINCE = "2026-12-01"   # the plan era (from Dec 2026); older games aren't analysed
GAME_COLS = "url, pgn, my_color, time_control, result, my_clock_end"


def pending(con: sqlite3.Connection, limit: int | None = None, since: str | None = None,
            url: str | None = None) -> list[dict]:
    """Newest first, so the nightly cap always covers the latest games. `url`: just that game, any time
    control (the review page's "Analyse now")."""
    todo = "NOT EXISTS (SELECT 1 FROM game_metrics m WHERE m.url = g.url AND m.run_key LIKE 'metrics·%')"
    if url:
        return [dict(r) for r in con.execute(
            f"SELECT {GAME_COLS} FROM games g WHERE url = ? AND pgn IS NOT NULL AND n_moves > 0 AND {todo} "
            f"UNION ALL SELECT {GAME_COLS} FROM lichess_games g WHERE url = ? AND pgn IS NOT NULL AND n_moves > 0 AND {todo}",
            (url, url))]
    sql = (f"SELECT {GAME_COLS}, end_time FROM games g WHERE {TEN} AND n_moves > 0 AND pgn IS NOT NULL "
           f"AND COALESCE(local_date, date(end_time, 'unixepoch')) >= ? AND {todo} "
           f"UNION ALL SELECT {GAME_COLS}, end_time FROM lichess_games g WHERE n_moves > 0 AND pgn IS NOT NULL "
           f"AND COALESCE(local_date, date(end_time, 'unixepoch')) >= ? AND {todo} ORDER BY end_time DESC")
    if limit:
        sql += f" LIMIT {int(limit)}"
    since = since or "0000"
    return [dict(r) for r in con.execute(sql, (since, since))]


def store(con: sqlite3.Connection, rows: list[dict], metrics: dict) -> None:
    upsert(con, "moves", ["url", "ply", "run_key"], columns(con, "moves"), rows)
    upsert(con, "game_metrics", ["url", "run_key"], columns(con, "game_metrics"), [metrics])
    con.commit()


def _analyse(eng: Engine, game: dict, run_key: str, on_position=None):
    from domains.chess.analysis.games import analyse_game

    def evaluate(b):
        out = eng.analyse(b, METRICS)
        if on_position:
            on_position()
        return out
    return analyse_game(evaluate, game, run_key)


def run(con: sqlite3.Connection, workers: int = 1, minutes: float | None = 12, limit: int | None = None,
        quiet: bool = False, since: str | None = None) -> dict:
    init(con)
    games = pending(con, limit, since)
    if not games:
        return {"analysed": 0, "left": 0}
    probe = Engine(profile=METRICS)
    run_key = probe.run_key(METRICS)
    row = run_row(run_key, METRICS, probe.version)
    con.execute(f"INSERT OR IGNORE INTO analysis_runs ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})",
                list(row.values()))
    con.commit()
    deadline = time.monotonic() + minutes * 60 if minutes else None
    done = 0
    t0 = time.monotonic()
    probe.close()
    for rows, metrics in parallel(games, workers, METRICS, lambda eng, g: _analyse(eng, g, run_key)):
        store(con, rows, metrics)
        done += 1
        if not quiet and workers > 1 and done % 25 == 0:
            rate = (time.monotonic() - t0) / done
            print(f"  {done}/{len(games)} · ~{rate * (len(games) - done) / 60:.0f} min left", flush=True)
        if deadline and time.monotonic() > deadline:
            break
    return {"analysed": done, "left": len(games) - done, "run_key": run_key,
            "minutes": round((time.monotonic() - t0) / 60, 1)}


def main() -> None:
    p = argparse.ArgumentParser(description="Stockfish over un-analysed rated 10|0 games")
    p.add_argument("--workers", type=int, default=1)
    p.add_argument("--minutes", type=float, default=12, help="stop after this (default 12; the nightly step limit is 15)")
    p.add_argument("--all", action="store_true", help="no time limit (the Mac backfill)")
    p.add_argument("--limit", type=int)
    p.add_argument("--since", default=ANALYSE_SINCE, help=f"only games from this local date (default {ANALYSE_SINCE})")
    a = p.parse_args()
    con = connect()
    try:
        out = run(con, a.workers, None if a.all else a.minutes, a.limit, since=a.since)
    finally:
        con.close()
    print(f"analysed {out['analysed']} games, {out['left']} left"
          + (f" · {out['run_key']} · {out['minutes']} min" if out.get("run_key") else ""))


if __name__ == "__main__":
    main()
