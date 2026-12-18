"""One game, for its review page (D4): the game, what the engine found, the lesson, its puzzles.

A game is addressed by its id (the last part of its url): chess.com's (digits) or Lichess's (8 letters/digits —
`lichess_games`, listed and reviewed only, never in the rating or the plan). The evaluation of every position comes
from my moves' rows: cp_before is the position before my move, cp_after the one before theirs — so the
whole game's curve is there without storing their moves. Key moments: my blunders and mistakes, and
their blunders (punished or not).
"""

from __future__ import annotations

import json
import sqlite3

from domains.chess.analysis.games import wc
from domains.chess.summary import current_account

GAME_KEYS = ["url", "pgn", "my_color", "result", "how", "opp_name", "opp_rating", "my_rating", "opening",
             "local_date", "start_utc", "time_control", "time_class", "rated", "my_clock_end", "duration_s",
             "session_pos", "loss_streak", "n_moves"]
MOVE_KEYS = ["ply", "move_no", "fen", "played_san", "played_uci", "best_uci", "best_line", "reply_line",
             "cp_before", "cp_after", "wc_loss", "label", "phase", "clock_left", "think_time", "opp_blundered",
             "punished"]


def game_id(url: str) -> str:
    return url.rstrip("/").rsplit("/", 1)[-1]


def find(con: sqlite3.Connection, gid: str) -> sqlite3.Row | None:
    for table in ("games", "lichess_games"):
        r = con.execute(f"SELECT * FROM {table} WHERE url LIKE ? ORDER BY end_time DESC LIMIT 1",
                        (f"%/{gid}",)).fetchone()
        if r is not None:
            return r
    return None


def is_lichess(g: sqlite3.Row) -> bool:
    return "lichess.org" in g["url"]


def score(cp: int | None) -> float | None:
    """Expected score from my side, 0–1 (Lichess win chance, rescaled)."""
    return None if cp is None else round((wc(cp) + 1) / 2, 3)


def curve(moves: list[dict]) -> list[dict]:
    """[{ply, score}] — ply = positions after that many half-moves (0 = start)."""
    pts: dict[int, float] = {}
    for m in moves:
        pts[m["ply"] - 1] = score(m["cp_before"])
        pts[m["ply"]] = score(m["cp_after"])
    return [{"ply": k, "score": v} for k, v in sorted(pts.items())]


def moments(moves: list[dict]) -> list[dict]:
    out = []
    for m in moves:
        if m["label"] in ("blunder", "mistake"):
            out.append({"ply": m["ply"], "kind": m["label"], "move_no": m["move_no"], "san": m["played_san"],
                        "best": (m["best_line"] or "").split(" ")[0] or None, "loss": m["wc_loss"],
                        "think": m["think_time"], "before": score(m["cp_before"]), "after": score(m["cp_after"])})
        if m["opp_blundered"]:
            out.append({"ply": m["ply"], "kind": "punished" if m["punished"] else "missed", "move_no": m["move_no"],
                        "san": m["played_san"], "best": (m["best_line"] or "").split(" ")[0] or None,
                        "think": m["think_time"], "before": score(m["cp_before"]), "after": score(m["cp_after"])})
    return out


def review(con: sqlite3.Connection, gid: str) -> dict | None:
    g = find(con, gid)
    if g is None:
        return None
    url = g["url"]
    run_key = con.execute("SELECT MIN(run_key) FROM game_metrics WHERE url=? AND run_key LIKE 'metrics·%'",
                          (url,)).fetchone()[0]
    moves, metrics = [], None
    if run_key:
        moves = [{k: r[k] for k in MOVE_KEYS} for r in
                 con.execute("SELECT * FROM moves WHERE url=? AND run_key=? ORDER BY ply", (url, run_key))]
        m = con.execute("SELECT * FROM game_metrics WHERE url=? AND run_key=?", (url, run_key)).fetchone()
        metrics = {k: m[k] for k in m.keys() if k not in ("url", "rule_flags")}
        metrics["rule_flags"] = json.loads(m["rule_flags"] or "{}")
    lesson = con.execute("SELECT lesson FROM reviews WHERE url=?", (url,)).fetchone()
    puzzles = [dict(r) for r in con.execute(
        """SELECT p.id, p.ply, p.move_no, p.kind, p.played_san, s.box, s.due, COALESCE(s.lapses, 0) AS lapses
           FROM puzzles p LEFT JOIN puzzle_state s ON s.puzzle_id = p.id
           WHERE p.url = ? AND p.retired = 0 ORDER BY p.ply""", (url,))]
    lichess = is_lichess(g)
    acc = current_account(con)
    nb = {}
    for key, op, order in (("prev", "<", "DESC"), ("next", ">", "ASC")):   # older / newer game on the same site
        if lichess:
            r = con.execute(f"SELECT url FROM lichess_games WHERE end_time {op} ? ORDER BY end_time {order} LIMIT 1",
                            (g["end_time"],)).fetchone()
        else:
            r = con.execute(f"SELECT url FROM games WHERE account=? AND time_class != 'daily' AND end_time {op} ? "
                            f"ORDER BY end_time {order} LIMIT 1", (acc, g["end_time"])).fetchone()
        nb[key] = game_id(r["url"]) if r else None
    have = g.keys()
    game = {k: (g[k] if k in have else None) for k in GAME_KEYS}
    if lichess:
        game["time_class"] = g["speed"]
    game["site"] = "lichess" if lichess else "chesscom"
    from domains.chess.analysis.job import read_status
    return {
        "id": gid, "game": game, "analysed": bool(run_key), "run_key": run_key,
        "moves": moves, "curve": curve(moves), "moments": moments(moves), "metrics": metrics,
        "lesson": lesson["lesson"] if lesson else None, "puzzles": puzzles, "job": read_status(url), **nb,
    }
