"""
Chess — the road to 2000 rapid (10|0) in 2027 (domains/chess, its own chess.db).

  GET  /chess/summary              rating vs milestone, process numbers, chains, composure, recent games
  GET  /chess/games                games list (?limit, offset, ten=1 for rated 10|0 only)
  POST /chess/gate                 the pre-game check: reads chess.com now, returns Play / Review / Stop
  POST /chess/gate/{id}/reason     why you're playing: training / bored / tilted → the verdict again
  GET  /chess/gate/pass            "go" | "check" — for the iPhone Shortcut on opening chess.com
  GET  /chess/gate/stats           checks by reason, played after a Stop
  POST /chess/reviews              {url, lesson}: the one line written before the engine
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


@router.get("/summary")
def summary(con: DB):
    return chess_summary.summary(con)


@router.get("/games")
def games(con: DB, limit: int = 50, offset: int = 0, ten: int = 0):
    return chess_summary.recent_games(con, min(max(limit, 1), 200), max(offset, 0), bool(ten))


@router.post("/gate")
def open_gate(con: DB):
    offline = False
    try:
        from domains.chess.sync import quick
        quick(con)
    except Exception as e:  # noqa: BLE001 — chess.com down: judge on what we have
        print(f"[chess] gate refresh failed: {e}")
        offline = True
    return {**gate.open_check(con), "offline": offline}


@router.post("/gate/{check_id}/reason")
def gate_reason(check_id: int, body: ReasonIn, con: DB):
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
