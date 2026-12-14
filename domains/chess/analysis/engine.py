"""Stockfish, with fixed profiles (SPEC §6.1) so a number means the same on the Mac and the Pi.

Nodes, not time: a node limit gives the same strength on any machine, so the Mac's backfill and the
Pi's nightly runs are comparable. Every result carries its run_key = profile · engine · nodes.

python-chess is imported lazily: the API boots without it (the Pi gets it with the D2 deploy).
"""

from __future__ import annotations

import os
import shutil
import socket
from dataclasses import dataclass
from datetime import datetime, timezone

CANDIDATES = ["/usr/local/bin/stockfish", "/opt/homebrew/bin/stockfish", "/usr/games/stockfish", "/usr/bin/stockfish"]


@dataclass(frozen=True)
class Profile:
    name: str
    nodes: int
    multipv: int = 1            # 0 = every legal move
    threads: int = 1
    hash_mb: int = 64
    max_seconds: float = 5.0    # ceiling next to the node limit (see below)


# Measured (Dec 2026): Stockfish 19 does ~216k nodes/s on one core of the Mac (i5-7360U); the Pi is
# several times slower. SPEC's 300k / 1.5M made the backfill > 1 day and the Pi ~1 game a night.
# 100k ≈ the prototype's depth (0.1–0.15 s on 4 threads), so the numbers stay comparable with
# TRAINING_PLAN's baseline (3.3 blunders/game); it still sees hung pieces and short tactics.
#
# max_seconds: Stockfish 19 sometimes ignores `go nodes` after earlier searches have filled its hash —
# one rook ending ran 969 s instead of 0.2 s (Dec 2026). The time ceiling stops it; normal positions
# finish on the node limit long before it, so results stay comparable.
METRICS = Profile("metrics", 100_000, max_seconds=5)
PUZZLE = Profile("puzzle", 500_000, multipv=0, max_seconds=20)   # total, across every legal move (≈ prototype 0.8 s × 4 threads)
REVIEW = Profile("review", 2_000_000, max_seconds=30)


class NoEngine(RuntimeError):
    pass


def engine_path() -> str:
    for p in [os.environ.get("STOCKFISH")] + CANDIDATES:
        if p and os.path.exists(p):
            return p
    found = shutil.which("stockfish")
    if found:
        return found
    raise NoEngine("Stockfish not found — on the Pi: sudo apt install stockfish (or set STOCKFISH)")


class Engine:
    """One Stockfish process. `analyse(board, profile)` → list of {move, cp, mate, pv} from the side to
    move's point of view, best first (one entry unless multipv)."""

    def __init__(self, path: str | None = None, profile: Profile = METRICS):
        self.path = path or engine_path()
        self.profile = profile
        self.restarts = 0
        self.skipped = 0
        self._start()
        name = self.sf.id.get("name", "Stockfish")
        self.version = name.replace("Stockfish", "sf").replace(" ", "").lower() or "sf"

    def _start(self):
        import chess.engine
        # timeout: python-chess gives up after this + the profile's max_seconds without an answer
        self.sf = chess.engine.SimpleEngine.popen_uci(self.path, timeout=10)
        self.sf.configure({"Threads": self.profile.threads, "Hash": self.profile.hash_mb})

    def _restart(self):
        self.restarts += 1
        try:
            self.sf.close()   # kills the process if it doesn't quit
        except Exception:  # noqa: BLE001
            pass
        self._start()

    def run_key(self, profile: Profile) -> str:
        return f"{profile.name}·{self.version}·{profile.nodes // 1000}k"

    def analyse(self, board, profile: Profile) -> list[dict]:
        """Each position on a cleared hash (`game=object()` → ucinewgame): the result doesn't depend on
        what was searched before, and Stockfish 19's node-limit hang (it only happens with a full hash)
        is avoided. If the engine still goes silent, it's restarted and the position tried once more;
        after that it's skipped ([]) rather than holding up the night."""
        import chess.engine
        n = board.legal_moves.count()
        if n == 0:
            return []
        multipv = n if profile.multipv == 0 else min(profile.multipv, n)
        limit = chess.engine.Limit(nodes=profile.nodes, time=profile.max_seconds)
        infos = None
        for _ in range(2):
            try:
                infos = self.sf.analyse(board, limit, multipv=multipv, game=object())
                break
            except (TimeoutError, chess.engine.EngineError, chess.engine.EngineTerminatedError):
                self._restart()
        if infos is None:
            self.skipped += 1
            return []
        if isinstance(infos, dict):
            infos = [infos]
        out = []
        for i in infos:
            pv = i.get("pv") or []
            if not pv:
                continue
            s = i["score"].pov(board.turn)
            out.append({"move": pv[0], "cp": s.score(mate_score=10000), "mate": s.mate(), "pv": pv})
        out.sort(key=lambda m: -m["cp"])
        return out

    def close(self):
        try:
            self.sf.quit()
        except Exception:  # noqa: BLE001
            pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


def run_row(run_key: str, profile: Profile, version: str) -> dict:
    return {"run_key": run_key, "profile": profile.name, "engine_version": version, "nodes": profile.nodes,
            "multipv": profile.multipv, "host": socket.gethostname(),
            "started_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}


def parallel(jobs, workers: int, profile: Profile, fn):
    """Run fn(engine, job) over jobs with `workers` engines, yielding results as they finish.

    Threads, not processes: Stockfish already runs in its own process, Python only feeds it. (A
    process pool hung for minutes at exit — python-chess keeps a thread per engine.) Errors in one
    job are printed and skipped. Stop early by breaking out of the loop; the workers finish their
    current job and leave."""
    import queue
    import threading

    todo: queue.Queue = queue.Queue()
    for j in jobs:
        todo.put(j)
    done_q: queue.Queue = queue.Queue()
    stop = threading.Event()

    def worker():
        eng = None
        try:
            eng = Engine(profile=profile)
            while not stop.is_set():
                try:
                    job = todo.get_nowait()
                except queue.Empty:
                    break
                try:
                    done_q.put(("ok", fn(eng, job)))
                except Exception as e:  # noqa: BLE001 — one bad game mustn't stop the night
                    done_q.put(("err", e))
        finally:
            if eng is not None:
                eng.close()
            done_q.put(("done", None))

    for _ in range(max(1, workers)):
        threading.Thread(target=worker, daemon=True).start()
    finished = 0
    try:
        while finished < max(1, workers):
            kind, val = done_q.get()
            if kind == "done":
                finished += 1
            elif kind == "err":
                print(f"  skipped a job: {val}", flush=True)
            else:
                yield val
    finally:
        stop.set()
