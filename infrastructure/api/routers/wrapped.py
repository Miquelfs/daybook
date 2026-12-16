"""Wrapped — story cards for a year, a birthday year, a decade, or the year after a life event."""

from __future__ import annotations

import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from domains.insights import wrapped as w
from infrastructure.db.connection import get_connection

router = APIRouter(prefix="/wrapped", tags=["wrapped"])
DB = Annotated[sqlite3.Connection, Depends(get_connection)]


def _chess():
    try:
        from domains.chess.db import connect, db_path
        return connect() if db_path().exists() else None
    except Exception:                                # chess is optional for a Wrapped
        return None


@router.get("")
def list_wrapped(conn: DB):
    """Every Wrapped there is to open, and the one Today offers right now (`fresh`)."""
    occ = w.occasions(conn)
    return {"occasions": occ, "fresh": w.pick_fresh(occ)}


@router.get("/{key}")
def get_wrapped(key: str, conn: DB):
    chess = _chess()
    try:
        out = w.wrapped(conn, key, chess)
    finally:
        if chess is not None:
            chess.close()
    if not out:
        raise HTTPException(status_code=404, detail="No such Wrapped")
    return out
