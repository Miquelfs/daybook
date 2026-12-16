"""Gear — your bikes, which bike each ride was on, and how the bikes compare (domains/training/bikes.py)."""

from __future__ import annotations

import sqlite3
from typing import Annotated, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from domains.training import bikes as b
from infrastructure.db.connection import get_connection

router = APIRouter(prefix="/gear", tags=["gear"])
DB = Annotated[sqlite3.Connection, Depends(get_connection)]


class BikeIn(BaseModel):
    name: Optional[str] = None
    kind: Optional[str] = None
    brand: Optional[str] = None
    model: Optional[str] = None
    year: Optional[int] = None
    weight_kg: Optional[float] = None
    frame_size: Optional[str] = None
    groupset: Optional[str] = None
    tyres: Optional[str] = None
    color: Optional[str] = None
    used_from: Optional[str] = None
    used_to: Optional[str] = None
    notes: Optional[str] = None
    retired: Optional[int] = None


class RidePick(BaseModel):
    bike_id: Optional[int] = None      # None = not one of my bikes
    auto: bool = False                 # back to the usage windows
    scope: str = "ride"                # 'ride' | 'trip' — every outdoor ride of the trip this one is on


@router.get("/bikes")
def list_bikes(conn: DB):
    b.ensure(conn)
    return b.overview(conn)


@router.post("/bikes", status_code=201)
def add_bike(body: BikeIn, conn: DB):
    b.ensure(conn)
    try:
        return b.save(conn, body.model_dump(exclude_none=True))
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))


@router.patch("/bikes/{bike_id}")
def edit_bike(bike_id: int, body: BikeIn, conn: DB):
    """Fields sent replace; send "" for used_to / used_from to clear them."""
    data = body.model_dump(exclude_unset=True)
    for k in ("used_from", "used_to", "brand", "model", "frame_size", "groupset", "tyres", "notes", "color"):
        if data.get(k) == "":
            data[k] = None
    try:
        out = b.save(conn, data, bike_id)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    if not out:
        raise HTTPException(status_code=404, detail="No such bike")
    return out


@router.delete("/bikes/{bike_id}", status_code=204)
def remove_bike(bike_id: int, conn: DB):
    b.delete(conn, bike_id)


@router.get("/bikes/{bike_id}/rides")
def bike_rides(bike_id: int, conn: DB):
    """0 = the rides with no bike (indoor, or not mine)."""
    return b.ride_list(conn, bike_id or None)


@router.get("/rides/{activity_id}")
def ride_bike(activity_id: str, conn: DB):
    b.ensure(conn)
    out = b.bike_of(conn, activity_id)
    if out is None:
        raise HTTPException(status_code=404, detail="Not a ride")
    bikes = [dict(r) for r in conn.execute("SELECT id, name, kind, color, retired, weight_kg FROM bikes ORDER BY retired, name")]
    return {**out, "bikes": bikes}


@router.put("/rides/{activity_id}")
def set_ride_bike(activity_id: str, body: RidePick, conn: DB):
    act = conn.execute("SELECT id, date FROM activities WHERE id = ?", (activity_id,)).fetchone()
    if act is None:
        raise HTTPException(status_code=404, detail="activity not found")
    ids, trip = [activity_id], None
    if body.scope == "trip":
        trip = conn.execute("""SELECT start_date, COALESCE(return_date, end_date) AS last, COALESCE(user_name, auto_name) AS name
                               FROM trips WHERE start_date <= ? AND COALESCE(return_date, end_date) >= ?
                               ORDER BY start_date DESC LIMIT 1""", (act["date"], act["date"])).fetchone()
        if trip is None:
            raise HTTPException(status_code=422, detail="this ride isn't on a detected trip")
        ids = [r["id"] for r in b.rides(conn, trip["start_date"], trip["last"]) if not b.is_indoor(r["activity_type"])]
    b.pick(conn, ids, body.bike_id, auto=body.auto)
    return {**(b.bike_of(conn, activity_id) or {}), "activity_ids": ids, "trip": trip["name"] if trip else None}
