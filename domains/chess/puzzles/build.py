"""My analysed mistakes → puzzles (SPEC §7.1). Port of ~/Desktop/chess/build_puzzles.py.

Candidates: my moves labelled mistake/blunder, and missed mates, from games since PUZZLES_SINCE — chess.com
and Lichess (`lichess_games`) alike; `source` says which (older
positions aren't my current habits). Stockfish scores EVERY legal move (profile `puzzle`), so the
trainer knows exactly which answers count; a position is kept only if
  - the best move holds (best_cp ≥ −150), and
  - ≤ 3 moves are within 0.08 win chance of the best (a clear answer), and
  - my game move isn't one of them, and loses ≥ 0.20 win chance.
The start position's full move list is stored with the puzzle (`analysis`), so the trainer opens with
every move's evaluation without asking an engine.

    python -m domains.chess.puzzles.build                  # Pi nightly (stops after --minutes)
    python -m domains.chess.puzzles.build --workers 4 --all  # Mac bulk (make chess-analyse)
"""

from __future__ import annotations

import argparse
import io
import json
import sqlite3
import time
from datetime import datetime, timezone

from domains.chess.analysis.engine import PUZZLE, Engine, parallel, run_row
from domains.chess.db import connect, init
from domains.chess.store import columns, upsert

PUZZLES_SINCE = "2026-12-01"
ACCEPT_MARGIN = 0.08
MAX_ACCEPTED = 3


def kind_of(m: dict) -> str:
    if m["cp_before"] >= 9000:
        return "missed_mate"
    if m["opp_blundered"]:
        return "missed_punish"
    if m["reply_captures"]:
        return "hung_material"
    return "other"


def themes_of(m: dict, kind: str, best_mate: int | None) -> list[str]:
    """Lichess-style themes to filter by and to link with the theme of the week (SPEC §7.2, first cut)."""
    out = {"hung_material": ["hangingPiece"], "missed_punish": ["missedPunish"], "missed_mate": []}.get(kind, [])
    if best_mate is not None and 0 < best_mate <= 3:
        out.append(f"mateIn{best_mate}")
    if m["move_no"] <= 12:
        out.append("opening")
    elif m["phase"] == "endgame":
        out.append("endgame")
    return out


def candidates(con: sqlite3.Connection, since: str = PUZZLES_SINCE, url: str | None = None) -> list[dict]:
    rows = con.execute("""
        SELECT m.*, g.pgn, g.my_color, g.local_date AS game_date
        FROM moves m JOIN (SELECT url, pgn, my_color, local_date, end_time FROM games
                           UNION ALL SELECT url, pgn, my_color, local_date, end_time FROM lichess_games) g USING (url)
        WHERE m.run_key LIKE 'metrics·%' AND (g.local_date >= ? OR g.url = ?) AND (? IS NULL OR g.url = ?)
          AND (m.label IN ('mistake', 'blunder') OR (m.cp_before >= 9000 AND m.cp_after < 9000))
          AND NOT EXISTS (SELECT 1 FROM puzzle_candidates_done d WHERE d.url = m.url AND d.ply = m.ply)
        GROUP BY m.url, m.ply
        ORDER BY g.end_time DESC, m.ply""", (since, url, url, url)).fetchall()
    return [dict(r) for r in rows]


def last_move_uci(pgn: str, ply: int) -> str | None:
    import chess.pgn
    moves = list(chess.pgn.read_game(io.StringIO(pgn)).mainline_moves())
    return moves[ply - 2].uci() if ply >= 2 and len(moves) >= ply - 1 else None


def judge(scored: list[dict], played_uci: str, fallback_cp: int) -> tuple[bool, str, dict]:
    """scored: every legal move from MY point of view, best first. → (keep, reason, facts)."""
    from domains.chess.analysis.games import wc
    best = scored[0]
    accepted = [s["uci"] for s in scored if wc(s["cp"]) >= wc(best["cp"]) - ACCEPT_MARGIN]
    played_cp = next((s["cp"] for s in scored if s["uci"] == played_uci), fallback_cp)
    facts = {"accepted": accepted, "played_cp": played_cp, "best_cp": best["cp"]}
    if best["cp"] < -150:
        return False, "lost anyway", facts
    if len(accepted) > MAX_ACCEPTED:
        return False, "no clear answer", facts
    if played_uci in accepted:
        return False, "game move was fine", facts
    if wc(best["cp"]) - wc(played_cp) < 0.2:
        return False, "small difference", facts
    return True, "kept", facts


def build_one(evaluate, m: dict, run_key: str) -> tuple[dict | None, dict]:
    """evaluate(board) → every legal move [{move, cp, mate, pv}] from the side to move's view."""
    import chess
    board = chess.Board(m["fen"])
    res = evaluate(board)
    scored = [{"uci": r["move"].uci(), "san": board.san(r["move"]), "cp": r["cp"], "mate": r["mate"],
               "pv": [x.uci() for x in r["pv"][:8]]} for r in res]
    done = {"url": m["url"], "ply": m["ply"], "kept": 0, "reason": "no moves"}
    if not scored:
        return None, done
    keep, reason, f = judge(scored, m["played_uci"], m["cp_after"])
    done.update(kept=int(keep), reason=reason)
    if not keep:
        return None, done
    kind = kind_of(m)
    puzzle = {
        "url": m["url"], "ply": m["ply"], "move_no": m["move_no"], "fen": m["fen"],
        "last_move_uci": last_move_uci(m["pgn"], m["ply"]), "my_color": m["my_color"],
        "played_san": m["played_san"], "played_uci": m["played_uci"], "played_cp": f["played_cp"],
        "best_cp": f["best_cp"], "accepted": json.dumps(f["accepted"]),
        "solution": json.dumps(scored[0]["pv"][:7]), "refutation": m["reply_line"], "kind": kind,
        "themes": json.dumps(themes_of(m, kind, scored[0]["mate"])), "phase": m["phase"],
        "game_date": m["game_date"], "source": "lichess" if m["url"].startswith("https://lichess.org/") else "own", "run_key": run_key,
        "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "analysis": json.dumps(scored),
    }
    return puzzle, done


def store(con: sqlite3.Connection, puzzle: dict | None, done: dict) -> None:
    if puzzle:
        cols = [c for c in columns(con, "puzzles") if c in puzzle]
        upsert(con, "puzzles", ["url", "ply"], cols, [puzzle])
    upsert(con, "puzzle_candidates_done", ["url", "ply"], ["url", "ply", "kept", "reason"], [done])
    con.commit()


def run(con: sqlite3.Connection, workers: int = 1, minutes: float | None = 5, since: str = PUZZLES_SINCE,
        quiet: bool = False, url: str | None = None) -> dict:
    init(con)
    cands = candidates(con, since, url)
    if not cands:
        return {"candidates": 0, "kept": 0, "left": 0}
    probe = Engine(profile=PUZZLE)
    run_key = probe.run_key(PUZZLE)
    row = run_row(run_key, PUZZLE, probe.version)
    con.execute(f"INSERT OR IGNORE INTO analysis_runs ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})",
                list(row.values()))
    con.commit()
    deadline = time.monotonic() + minutes * 60 if minutes else None
    kept = done = 0
    probe.close()
    for p, d in parallel(cands, workers, PUZZLE, lambda eng, m: build_one(lambda b: eng.analyse(b, PUZZLE), m, run_key)):
        store(con, p, d)
        kept += bool(p)
        done += 1
        if not quiet and workers > 1 and done % 50 == 0:
            print(f"  {done}/{len(cands)} · kept {kept}", flush=True)
        if deadline and time.monotonic() > deadline:
            break
    return {"candidates": done, "kept": kept, "left": len(cands) - done}


def main() -> None:
    p = argparse.ArgumentParser(description="My mistakes → puzzles")
    p.add_argument("--workers", type=int, default=1)
    p.add_argument("--minutes", type=float, default=5)
    p.add_argument("--all", action="store_true")
    p.add_argument("--since", default=PUZZLES_SINCE)
    a = p.parse_args()
    con = connect()
    try:
        out = run(con, a.workers, None if a.all else a.minutes, a.since)
    finally:
        con.close()
    print(f"puzzles: {out['candidates']} candidates checked, {out['kept']} kept, {out['left']} left")


if __name__ == "__main__":
    main()
