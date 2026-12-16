"""Shows/movies API router — watch log."""

import sqlite3
import threading
from typing import Annotated, Optional

from fastapi import APIRouter, Depends, HTTPException, Query

from infrastructure.api.db import get_db
from domains.shows import store
from infrastructure.api.models.shows import ShowIn, ShowOut, ShowPatch, ShowStats

router = APIRouter(prefix="/shows", tags=["shows"])

DB = Annotated[sqlite3.Connection, Depends(get_db)]


def _row_to_show(row: sqlite3.Row) -> ShowOut:
    return ShowOut(
        id=row["id"],
        title=row["title"],
        date_started=row["date_started"],
        date_watched=row["date_watched"],
        type=row["type"],
        genre=row["genre"],
        platform=row["platform"],
        companions=row["companions"],
        rating_mf=row["rating_mf"],
        rating_ad=row["rating_ad"],
        notes=row["notes"],
        cover_url=row["cover_url"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _ensure_table(conn: sqlite3.Connection) -> None:
    store.ensure(conn)


def _bg_cover(show_id: int) -> None:
    """Look the poster up after the response (a slow iTunes never holds a save)."""
    from infrastructure.db.connection import get_connection
    conn = get_connection()
    try:
        store.fill_cover(conn, show_id)
    finally:
        conn.close()


def _cover_later(show_id: int) -> None:
    threading.Thread(target=_bg_cover, args=(show_id,), daemon=True).start()


@router.get("/stats", response_model=ShowStats)
def get_stats(year: Optional[int] = Query(None), conn: DB = None):
    _ensure_table(conn)
    year_clause = "AND substr(date_watched,1,4)=?" if year else ""
    year_params: tuple = (str(year),) if year else ()

    total = conn.execute(
        f"SELECT COUNT(*) FROM shows WHERE date_watched IS NOT NULL {year_clause}",
        year_params,
    ).fetchone()[0]

    by_year: dict = {}
    for row in conn.execute(
        "SELECT substr(date_watched,1,4) AS y, COUNT(*) AS c FROM shows "
        "WHERE date_watched IS NOT NULL GROUP BY y ORDER BY y DESC"
    ).fetchall():
        by_year[row["y"]] = row["c"]

    by_type: dict = {}
    for row in conn.execute(
        f"SELECT type, COUNT(*) AS c FROM shows WHERE type IS NOT NULL {year_clause} GROUP BY type",
        year_params,
    ).fetchall():
        by_type[row["type"]] = row["c"]

    by_genre: dict = {}
    for row in conn.execute(
        f"SELECT genre, COUNT(*) AS c FROM shows WHERE genre IS NOT NULL {year_clause} GROUP BY genre ORDER BY c DESC",
        year_params,
    ).fetchall():
        by_genre[row["genre"]] = row["c"]

    by_platform: dict = {}
    for row in conn.execute(
        f"SELECT platform, COUNT(*) AS c FROM shows WHERE platform IS NOT NULL {year_clause} GROUP BY platform ORDER BY c DESC",
        year_params,
    ).fetchall():
        by_platform[row["platform"]] = row["c"]

    avg_row = conn.execute(
        f"SELECT ROUND(AVG(rating_mf),1) FROM shows WHERE rating_mf IS NOT NULL {year_clause}",
        year_params,
    ).fetchone()
    avg_rating_mf = avg_row[0] if avg_row else None

    top_rated = [
        {"id": r["id"], "title": r["title"], "type": r["type"], "rating_mf": r["rating_mf"], "cover_url": r["cover_url"]}
        for r in conn.execute(
            f"SELECT id, title, type, rating_mf, cover_url FROM shows "
            f"WHERE rating_mf IS NOT NULL {year_clause} ORDER BY rating_mf DESC, date_watched DESC LIMIT 10",
            year_params,
        ).fetchall()
    ]

    return ShowStats(
        total=total,
        by_year=by_year,
        by_type=by_type,
        by_genre=by_genre,
        by_platform=by_platform,
        avg_rating_mf=avg_rating_mf,
        top_rated=top_rated,
    )


@router.get("", response_model=list[ShowOut])
def list_shows(
    year: Optional[int] = Query(None),
    date: Optional[str] = Query(None),
    type: Optional[str] = Query(None),
    genre: Optional[str] = Query(None),
    platform: Optional[str] = Query(None),
    conn: DB = None,
):
    _ensure_table(conn)
    clauses, params = [], []
    if date:   # any day of the watch: a film over two evenings shows on both
        clauses.append("(date_watched=? OR (date_started IS NOT NULL AND date_started<=? AND COALESCE(date_watched, date_started)>=?))")
        params += [date, date, date]
    elif year:
        clauses.append("substr(date_watched,1,4)=?")
        params.append(str(year))
    if type:
        clauses.append("type=?")
        params.append(type)
    if genre:
        clauses.append("genre LIKE ?")
        params.append(f"%{genre}%")
    if platform:
        clauses.append("platform=?")
        params.append(platform)
    where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    rows = conn.execute(
        f"SELECT * FROM shows {where} ORDER BY date_watched DESC NULLS LAST",
        params,
    ).fetchall()
    return [_row_to_show(r) for r in rows]


@router.get("/{show_id}", response_model=ShowOut)
def get_show(show_id: int, conn: DB = None):
    _ensure_table(conn)
    row = conn.execute("SELECT * FROM shows WHERE id=?", (show_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Show not found")
    return _row_to_show(row)


@router.post("", response_model=ShowOut, status_code=201)
def create_show(body: ShowIn, conn: DB = None):
    _ensure_table(conn)
    cur = conn.execute(
        """INSERT INTO shows
            (title, date_started, date_watched, type, genre, platform,
             companions, rating_mf, rating_ad, notes)
           VALUES (?,?,?,?,?,?,?,?,?,?)""",
        (body.title, body.date_started, body.date_watched, body.type, body.genre, body.platform,
         body.companions, body.rating_mf, body.rating_ad, body.notes),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM shows WHERE id=?", (cur.lastrowid,)).fetchone()
    _cover_later(cur.lastrowid)
    return _row_to_show(row)


@router.patch("/{show_id}", response_model=ShowOut)
def update_show(show_id: int, body: ShowPatch, conn: DB = None):
    _ensure_table(conn)
    existing = conn.execute("SELECT * FROM shows WHERE id=?", (show_id,)).fetchone()
    if not existing:
        raise HTTPException(status_code=404, detail="Show not found")
    # Only what was sent; "" clears a field (an end date, a note, the cover).
    updates = {k: (None if v == "" else v) for k, v in body.model_dump(exclude_unset=True).items()}
    if "title" in updates and not updates["title"]:
        raise HTTPException(status_code=422, detail="A title is needed")
    if not updates:
        return _row_to_show(existing)
    set_clause = ", ".join(f"{k}=?" for k in updates) + ", updated_at=datetime('now')"
    conn.execute(
        f"UPDATE shows SET {set_clause} WHERE id=?",
        [*updates.values(), show_id],
    )
    conn.commit()
    row = conn.execute("SELECT * FROM shows WHERE id=?", (show_id,)).fetchone()
    if ("title" in updates or "type" in updates) and "cover_url" not in updates and not row["cover_url"]:
        _cover_later(show_id)
    return _row_to_show(row)


@router.post("/{show_id}/cover", response_model=ShowOut)
def refetch_cover(show_id: int, conn: DB = None):
    """Look the poster up again now (after fixing a title, or when the first try missed)."""
    _ensure_table(conn)
    if not conn.execute("SELECT 1 FROM shows WHERE id=?", (show_id,)).fetchone():
        raise HTTPException(status_code=404, detail="Show not found")
    conn.execute("UPDATE shows SET cover_url=NULL WHERE id=?", (show_id,))
    store.fill_cover(conn, show_id)
    return _row_to_show(conn.execute("SELECT * FROM shows WHERE id=?", (show_id,)).fetchone())


@router.delete("/{show_id}", status_code=204)
def delete_show(show_id: int, conn: DB = None):
    _ensure_table(conn)
    conn.execute("DELETE FROM shows WHERE id=?", (show_id,))
    conn.commit()
