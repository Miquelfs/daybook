"""Analyse one game now — the review page's "Analyse now" (D4).

Runs in its own process, never in the API (like Coll's course builds): the API starts
`python -m domains.chess.analysis.job <url>` and reads the status file it keeps up to date —
{state: running | done | failed, stage: engine | puzzles, done, total, started, finished, error, pid}.
The METRICS profile on the Pi is a minute or three per game; puzzles from its mistakes follow.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import sys
import time
from pathlib import Path

from domains.chess.db import connect, db_path, init


def status_path(url: str) -> Path:
    """Under data/ (never touched by a deploy's rsync --delete); next to chess.db when CHESS_DB points elsewhere."""
    from domains.chess.db import DEFAULT_PATH, ROOT
    base = ROOT / "data" if db_path() == DEFAULT_PATH else db_path().parent
    return base / "chess_jobs" / f"{hashlib.sha1(url.encode()).hexdigest()[:16]}.json"


def read_status(url: str) -> dict | None:
    p = status_path(url)
    if not p.exists():
        return None
    try:
        st = json.loads(p.read_text())
    except ValueError:
        return None
    if st.get("state") == "running":
        if st.get("pid") is None:      # just started from the API: the job writes its pid in a moment
            fresh = time.time() - st.get("asked", 0) < 30
            if not fresh:
                st.update(state="failed", error="the analysis didn't start")
        elif not _alive(st["pid"]):
            st.update(state="failed", error="the analysis stopped (Pi restarted?)")
    return st


def _alive(pid: int) -> bool:
    try:                                # reap it if it's our finished child, so it doesn't look alive
        if os.waitpid(pid, os.WNOHANG)[0] == pid:
            return False
    except ChildProcessError:
        pass
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _write(url: str, st: dict) -> None:
    p = status_path(url)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(st))
    tmp.replace(p)


def analyse(url: str) -> dict:
    import chess.pgn
    from domains.chess.analysis.engine import METRICS, Engine, run_row
    from domains.chess.analysis.run import _analyse, pending, store
    from domains.chess.puzzles import build

    st = {"state": "running", "stage": "engine", "done": 0, "total": 0, "pid": os.getpid(),
          "started": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    _write(url, st)
    con = connect()
    try:
        init(con)
        games = pending(con, url=url)
        if games:
            g = games[0]
            st["total"] = sum(1 for _ in chess.pgn.read_game(io.StringIO(g["pgn"])).mainline()) + 1
            _write(url, st)
            eng = Engine(profile=METRICS)
            try:
                run_key = eng.run_key(METRICS)
                row = run_row(run_key, METRICS, eng.version)
                con.execute(f"INSERT OR IGNORE INTO analysis_runs ({', '.join(row)}) VALUES "
                            f"({', '.join('?' * len(row))})", list(row.values()))

                def tick():
                    st["done"] += 1
                    if st["done"] % 4 == 0:
                        _write(url, st)
                rows, metrics = _analyse(eng, g, run_key, tick)
                store(con, rows, metrics)
            finally:
                eng.close()
        st.update(stage="puzzles", done=0, total=0)
        _write(url, st)
        st["puzzles"] = build.run(con, minutes=None, quiet=True, url=url)
        st.update(state="done", finished=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    except Exception as e:  # noqa: BLE001 — the page shows it
        st.update(state="failed", error=f"{type(e).__name__}: {e}")
    finally:
        con.close()
        _write(url, st)
    return st


def start(url: str) -> dict:
    """From the API: start the job unless one is already running for this game."""
    import subprocess
    cur = read_status(url)
    if cur and cur.get("state") == "running":
        return cur
    st = {"state": "running", "stage": "engine", "done": 0, "total": 0, "pid": None, "asked": time.time(),
          "started": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    _write(url, st)                     # before the job starts, so its own first write always wins
    root = Path(__file__).resolve().parents[3]
    cmd = [sys.executable, "-m", "domains.chess.analysis.job", url]
    if os.path.exists("/usr/bin/nice"):
        cmd = ["/usr/bin/nice", "-n", "10", *cmd]
    subprocess.Popen(cmd, cwd=root, start_new_session=True, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, env={**os.environ, "CHESS_DB": str(db_path())})
    return st


if __name__ == "__main__":
    print(json.dumps(analyse(sys.argv[1])))
