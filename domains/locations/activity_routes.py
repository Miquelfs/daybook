"""The day map's activity tracks: a run or ride the watch recorded while the phone stayed home.

Overland only knows where the phone was, so a run without it reads as a day spent at home. Every
activity on the day with a GPS track (Garmin / Strava summary polyline) is checked against the day's
phone GPS: when less than COVERED of its track has a phone point nearby (Grid of NEAR_M cells), its track is
added to the day's map as its own line (`activity_route`), never joined to the phone's route and
never a place. Computed on every read, so every past day gets it too.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from domains.health.geo import Grid, decode, sample

DAYBOOK_DB = Path(__file__).parents[2] / "infrastructure" / "db" / "daybook.db"

NEAR_M = 150          # a phone point in the 3×3 cells around (≈ 150–300 m) counts as "the phone was there"
COVERED = 0.6         # share of the track the phone must cover for its own route to do
STEP_M = 100          # check the track every 100 m
INDOOR = ("indoor", "virtual", "treadmill", "trainer", "pool")


def _utc(start_time: str, off_min: int) -> datetime | None:
    try:
        t = datetime.fromisoformat(str(start_time).replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return None
    if t.tzinfo:
        return t.astimezone(timezone.utc).replace(tzinfo=None)
    return t - timedelta(minutes=off_min)


def activities(conn: sqlite3.Connection, date: str) -> list[dict]:
    """The day's outdoor activities with a track: id, name, type, UTC start/end, [(lat, lng)]."""
    off = conn.execute("SELECT utc_offset_min FROM wellness_daily WHERE date=?", (date,)).fetchone()
    off_min = off[0] if off and off[0] is not None else 0
    out = []
    for a in conn.execute("""SELECT id, name, activity_type, start_time, duration_seconds, polyline FROM activities
                             WHERE date=? AND polyline IS NOT NULL AND polyline != '' ORDER BY start_time""", (date,)):
        if any(w in (a[2] or "").lower() for w in INDOOR):
            continue
        try:
            pts = decode(a[5])
        except (IndexError, TypeError):
            continue
        if len(pts) < 2:
            continue
        start = _utc(a[3], off_min) if a[3] else None
        end = start + timedelta(seconds=a[4] or 0) if start else None
        out.append({"id": a[0], "name": a[1], "type": a[2], "start": start, "end": end, "pts": pts})
    return out


def covered(track: list[tuple[float, float]], phone: list[tuple[float, float]]) -> float:
    """Share of the track (0–1) that has a phone point within NEAR_M."""
    if not phone:
        return 0.0
    grid = Grid(NEAR_M, track[0][0])
    for p in phone:
        grid.add(p)
    probe = sample(track, STEP_M) or track
    return sum(1 for p in probe if grid.near(p)) / len(probe)


def _iso(t: datetime | None) -> str | None:
    return t.strftime("%Y-%m-%dT%H:%M:%SZ") if t else None


def features(date: str, phone_features: list[dict], db: Path = DAYBOOK_DB) -> list[dict]:
    """GeoJSON LineStrings for the day's activities the phone's GPS missed."""
    if not db.exists():
        return []
    phone: list[tuple[float, float]] = []
    for f in phone_features:
        g = f["geometry"]
        coords = g["coordinates"] if g["type"] == "LineString" else [g["coordinates"]]
        phone.extend((lat, lng) for lng, lat in coords)
    con = sqlite3.connect(db, timeout=10)
    try:
        acts = activities(con, date)
    except sqlite3.OperationalError:
        return []
    finally:
        con.close()
    out = []
    for a in acts:
        if covered(a["pts"], phone) >= COVERED:
            continue
        out.append({"type": "Feature",
                    "geometry": {"type": "LineString", "coordinates": [[lng, lat] for lat, lng in a["pts"]]},
                    "properties": {"segment_start": _iso(a["start"]) or f"{date}T12:00:00Z",   # never null: pages sort by it
                                   "segment_end": _iso(a["end"]) or f"{date}T12:00:00Z",
                                   "place_name": None, "semantic_type": None, "city": None, "country": None,
                                   "activity_type": a["type"], "motion": None, "passing": True,
                                   "activity_route": True, "activity_id": a["id"], "activity_name": a["name"]}})
    return out
