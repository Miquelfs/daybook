"""
Chess — the road to 2000 rapid (10|0) in 2027 (domains/chess, its own chess.db).

  GET  /chess/summary              rating vs milestone, process numbers, chains, composure, recent games
  GET  /chess/games                games list (?limit, offset, ten=1 for rated 10|0 only, lichess=1 to mix in Lichess)
  POST /chess/sync                 chess.com now (the Sync button) → the newest game
  GET  /chess/games/{id}/review    one game: moves + evals, key moments, metrics, lesson, its puzzles
  POST /chess/games/{id}/analyse   Stockfish on that game now (own process), progress in the review
  POST /chess/gate                 the pre-game check: reads chess.com now, returns Play / Review / Stop
  POST /chess/gate/{id}/reason     why you're playing: training / bored / tilted → the verdict again
  GET  /chess/gate/pass            "go" | "check" — for the iPhone Shortcut on opening chess.com
  GET  /chess/gate/stats           checks by reason, played after a Stop
  POST /chess/reviews              {url, lesson}: the one line written before the engine
  GET  /chess/today                the day's checklist (ticked by the data) + training streak
  POST /chess/today/tick           {item, done}: Sunday's hand ticks (endgame, week)
  GET  /chess/puzzles/queue        today's puzzles (due, then up to 10 new) with facts + start analysis
  GET  /chess/puzzles/stats        seen / mastered / due / 7-day accuracy / repeats
  GET  /chess/puzzles/{id}         one puzzle
  POST /chess/puzzles/{id}/answer  {correct, hint, answer_uci, seconds}
  POST /chess/puzzles/{id}/flag    {question} → queued for Claude
  GET  /chess/why                  ?fen&uci&line=uci,uci — facts + board shapes for any move of mine
  GET  /chess/flags?pending=1      flagged puzzles for /explain-puzzles (Claude Code on the Mac)
  PUT  /chess/flags/{id}           {explanation, by}
python-chess is imported inside the puzzle/why endpoints: the API boots without it.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel

from domains.chess import gate, summary as chess_summary
from domains.chess.db import get_chess_db
from domains.chess.plan import PLAN_START

router = APIRouter(prefix="/chess", tags=["chess"])
DB = Annotated[sqlite3.Connection, Depends(get_chess_db)]


class ReasonIn(BaseModel):
    reason: str


class LessonIn(BaseModel):
    url: str
    lesson: str


class AnswerIn(BaseModel):
    correct: bool
    hint: bool = False
    answer_uci: str | None = None
    seconds: float | None = None
    device: str | None = None


class FlagIn(BaseModel):
    question: str | None = None


class ExplanationIn(BaseModel):
    explanation: str
    by: str = "claude-code"


@router.get("/summary")
def summary(con: DB):
    return chess_summary.summary(con)


@router.get("/games")
def games(con: DB, limit: int = 50, offset: int = 0, ten: int = 0, lichess: int = 0):
    return chess_summary.recent_games(con, min(max(limit, 1), 200), max(offset, 0), bool(ten), bool(lichess))


@router.post("/sync")
def sync_now(con: DB):
    """The Sync button: chess.com's open month right now → the newest game."""
    import time
    from domains.chess.sync import quick
    try:
        out = quick(con)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"chess.com didn't answer: {e}")
    _chesscom_read["at"] = time.time()
    latest = chess_summary.recent_games(con, 1)
    return {"changed": (out or {}).get("changed", 0), "latest": latest[0] if latest else None}


@router.get("/games/{gid}/review")
def game_review(gid: str, con: DB):
    from domains.chess import review
    r = review.review(con, gid)
    if r is None:
        raise HTTPException(404, "no such game — try Sync")
    return r


@router.post("/games/{gid}/analyse")
def game_analyse(gid: str, con: DB):
    """Stockfish on this one game now, in its own process (a few minutes on the Pi); poll the review."""
    from domains.chess import review
    from domains.chess.analysis.engine import NoEngine, engine_path
    g = review.find(con, gid)
    if g is None:
        raise HTTPException(404, "no such game")
    try:
        engine_path()
    except NoEngine as e:
        raise HTTPException(503, str(e))
    from domains.chess.analysis.job import start
    return start(g["url"])


@router.post("/gate")
def open_gate(con: DB):
    offline = False
    try:
        from domains.chess.sync import quick
        quick(con)
    except Exception as e:  # noqa: BLE001 — chess.com down: judge on what we have
        print(f"[chess] gate refresh failed: {e}")
        offline = True
    _lichess_now(con)
    return {**gate.open_check(con), "offline": offline}


def _lichess_now(con: sqlite3.Connection) -> None:
    try:
        from domains.chess.sources.lichess import quick
        quick(con)
    except Exception as e:  # noqa: BLE001 — Lichess down or token refused: judge on what's synced
        print(f"[chess] lichess refresh failed: {e}")


class TickIn(BaseModel):
    item: str
    done: bool = True


_chesscom_read: dict[str, float] = {}


def _chesscom_now(con: sqlite3.Connection, min_gap_s: int = 120) -> None:
    """The open month from chess.com (one ETag request), at most every `min_gap_s`."""
    import time
    if time.time() - _chesscom_read.get("at", 0) < min_gap_s:
        return
    _chesscom_read["at"] = time.time()
    try:
        from domains.chess.sync import quick
        quick(con)
    except Exception as e:  # noqa: BLE001 — chess.com down: the hourly sync catches up
        print(f"[chess] chess.com refresh failed: {e}")


@router.get("/today")
def today_list(con: DB):
    """The day's checklist + training streak (reads chess.com and Lichess first, throttled)."""
    from domains.chess import today
    _chesscom_now(con)
    _lichess_now(con)
    return today.checklist(con)


@router.post("/today/tick")
def today_tick(body: TickIn, con: DB):
    from domains.chess import today
    try:
        return today.tick(con, body.item, body.done)
    except ValueError as e:
        raise HTTPException(422, str(e))


@router.post("/gate/{check_id}/reason")
def gate_reason(check_id: int, body: ReasonIn, con: DB):
    _lichess_now(con)
    try:
        return gate.set_reason(con, check_id, body.reason)
    except ValueError as e:
        raise HTTPException(422, str(e))
    except KeyError:
        raise HTTPException(404, "no such check")


@router.get("/gate/pass", response_class=PlainTextResponse)
def gate_pass(con: DB):
    return "go" if gate.passes(con) else "check"


@router.get("/gate/stats")
def gate_stats(con: DB, days: int = 90):
    since = max(PLAN_START, (date.today() - timedelta(days=days)).isoformat())
    return gate.stats(con, since)


@router.post("/reviews")
def save_lesson(body: LessonIn, con: DB):
    try:
        gate.save_lesson(con, body.url, body.lesson)
    except ValueError as e:
        raise HTTPException(422, str(e))
    except KeyError:
        raise HTTPException(404, "unknown game")
    return {"ok": True}


# ── Puzzles (D3) ────────────────────────────────────────────────────────────────

@router.get("/puzzles/queue")
def puzzle_queue(con: DB):
    from domains.chess.plan import theme_of_week
    from domains.chess.puzzles import schedule
    return schedule.queue(con, theme=theme_of_week(date.today())["key"])


@router.get("/puzzles/stats")
def puzzle_stats(con: DB):
    from domains.chess.puzzles import schedule
    return schedule.stats(con)


@router.get("/puzzles/{puzzle_id}")
def puzzle_one(puzzle_id: int, con: DB):
    from domains.chess.puzzles import schedule
    p = schedule.one(con, puzzle_id)
    if p is None:
        raise HTTPException(404, "no such puzzle")
    return p


@router.post("/puzzles/{puzzle_id}/answer")
def puzzle_answer(puzzle_id: int, body: AnswerIn, con: DB):
    from domains.chess.puzzles import schedule
    try:
        return schedule.answer(con, puzzle_id, body.correct, body.hint, body.answer_uci, body.seconds, body.device)
    except KeyError:
        raise HTTPException(404, "no such puzzle")


@router.post("/puzzles/{puzzle_id}/flag")
def puzzle_flag(puzzle_id: int, body: FlagIn, con: DB):
    from domains.chess.puzzles import schedule
    if not con.execute("SELECT 1 FROM puzzles WHERE id=?", (puzzle_id,)).fetchone():
        raise HTTPException(404, "no such puzzle")
    return schedule.flag(con, puzzle_id, body.question)


@router.get("/why")
def why(fen: str, uci: str, line: str = ""):
    """Facts for MY move `uci` in `fen`; `line` = the opponent's best answer after it (from the phone's engine)."""
    from domains.chess.analysis import explain
    try:
        return explain.why(fen, uci, [u for u in line.split(",") if u], is_best=False)
    except ValueError as e:
        raise HTTPException(422, str(e))


@router.get("/flags")
def flags(con: DB, pending: int = 1):
    from domains.chess.puzzles import schedule
    if pending:
        return schedule.pending_flags(con)
    return [dict(r) for r in con.execute("SELECT * FROM puzzle_flags ORDER BY flagged_at DESC")]


@router.put("/flags/{puzzle_id}")
def put_flag(puzzle_id: int, body: ExplanationIn, con: DB):
    from domains.chess.puzzles import schedule
    try:
        schedule.explain_flag(con, puzzle_id, body.explanation, body.by)
    except ValueError as e:
        raise HTTPException(422, str(e))
    except KeyError:
        raise HTTPException(404, "puzzle not flagged")
    return {"ok": True}
