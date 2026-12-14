"""One-time move of the prototype trainer's progress (~/Desktop/chess/data/games.db) to the Pi.

Puzzle ids differ between the prototype and Daybook, so progress travels by (url, ply). It is written
only where the Pi has nothing yet for that puzzle — never over progress made in Daybook — so running it
twice changes nothing. (Progress is Pi-only data: this is its one, narrow way in, not transfer.py.)

    python -m domains.chess.puzzles.prototype export ~/Desktop/chess/data/games.db data/chess_export/progress.json   # Mac
    python -m domains.chess.puzzles.prototype import data/chess_import/progress.json                                 # Pi
"""

from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

from domains.chess.db import connect, init


def export(proto_db: str, out: str) -> int:
    con = sqlite3.connect(proto_db)
    con.row_factory = sqlite3.Row
    have = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    items = []
    for p in con.execute("SELECT id, url, ply FROM puzzles"):
        st = con.execute("SELECT box, due FROM puzzle_state WHERE puzzle_id=?", (p["id"],)).fetchone() \
            if "puzzle_state" in have else None
        revs = [dict(r) for r in con.execute(
            "SELECT reviewed_at, correct, answer, seconds FROM puzzle_reviews WHERE puzzle_id=? ORDER BY reviewed_at",
            (p["id"],))] if "puzzle_reviews" in have else []
        fl = con.execute("SELECT flagged_at, question, explanation, explained_at FROM puzzle_flags WHERE puzzle_id=?",
                         (p["id"],)).fetchone() if "puzzle_flags" in have else None
        if st or revs or fl:
            items.append({"url": p["url"], "ply": p["ply"], "state": dict(st) if st else None, "reviews": revs,
                          "flag": dict(fl) if fl else None})
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text(json.dumps({"format": 1, "items": items}, indent=1))
    return len(items)


def import_progress(con: sqlite3.Connection, path: str) -> dict:
    init(con)
    data = json.loads(Path(path).read_text())
    out = {"matched": 0, "missing": 0, "states": 0, "reviews": 0, "flags": 0}
    for it in data.get("items", []):
        r = con.execute("SELECT id, played_uci FROM puzzles WHERE url=? AND ply=?", (it["url"], it["ply"])).fetchone()
        if r is None:
            out["missing"] += 1        # Daybook didn't keep this position as a puzzle
            continue
        out["matched"] += 1
        pid = r["id"]
        st = it.get("state")
        if st and not con.execute("SELECT 1 FROM puzzle_state WHERE puzzle_id=?", (pid,)).fetchone():
            lapses = sum(1 for v in it["reviews"] if not v["correct"])
            con.execute("INSERT INTO puzzle_state (puzzle_id, box, due, lapses, last_reviewed) VALUES (?,?,?,?,?)",
                        (pid, st["box"], st["due"], lapses, it["reviews"][-1]["reviewed_at"] if it["reviews"] else None))
            out["states"] += 1
        if it["reviews"] and not con.execute("SELECT 1 FROM puzzle_reviews WHERE puzzle_id=?", (pid,)).fetchone():
            for v in it["reviews"]:
                con.execute("""INSERT INTO puzzle_reviews (puzzle_id, reviewed_at, correct, hint, answer_uci, seconds,
                               repeated_game_move, device) VALUES (?,?,?,0,?,?,?, 'prototype')""",
                            (pid, v["reviewed_at"], v["correct"], v["answer"], v["seconds"],
                             int(bool(v["answer"]) and v["answer"] == r["played_uci"])))
                out["reviews"] += 1
        fl = it.get("flag")
        if fl and not con.execute("SELECT 1 FROM puzzle_flags WHERE puzzle_id=?", (pid,)).fetchone():
            con.execute("""INSERT INTO puzzle_flags (puzzle_id, flagged_at, question, explanation, explained_at, explained_by)
                           VALUES (?,?,?,?,?,?)""", (pid, fl["flagged_at"], fl["question"], fl["explanation"],
                                                    fl["explained_at"], "claude-code" if fl["explanation"] else None))
            out["flags"] += 1
    con.commit()
    return out


def main() -> None:
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "export" and len(sys.argv) == 4:
        print(f"{export(sys.argv[2], sys.argv[3])} puzzles with progress → {sys.argv[3]}")
    elif cmd == "import" and len(sys.argv) == 3:
        con = connect()
        try:
            print(import_progress(con, sys.argv[2]))
        finally:
            con.close()
    else:
        print(__doc__)
        sys.exit(2)


if __name__ == "__main__":
    main()
