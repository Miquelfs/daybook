"""
Repair rides whose numbers came half from the watch, half from Strava (the Strava sync is retired; this
cleans up what it left).

  1. Strava's track on a partial watch recording. When the watch had no GPS (or stopped early), the
     Strava sync gave the Garmin row Strava's polyline but kept the watch's distance: Girona–Barcelona
     showed 46.6 km on a 118 km track. The row takes Strava's distance / times / climbing (its raw JSON
     in data/raw/strava, else the track's length), and other watch recordings of the same ride that day
     — the watch saved it in parts — are merged into it (activity_duplicates, like device twins).
  2. Strava copies never linked to the watch's recording (start within 30 min, same sport, distance within
     5 %): the Garmin row gets the strava_id, so the usual de-duplication hides the copy everywhere.

Idempotent — a repaired ride no longer qualifies.

    python -m domains.health.distance_repair            # what it would do
    python -m domains.health.distance_repair --apply
"""

from __future__ import annotations

import argparse
import json
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

from domains.health.activity_analysis import is_indoor, sport_of
from domains.health.geo import decode, length_m

RAW = Path(__file__).parents[2] / "data" / "raw" / "strava" / "activities"
MIN_GAP_KM = 5.0
MIN_RATIO = 1.3
TWIN_START_S = 30 * 60
TWIN_DIST = 0.05


def _t(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")[:19])
    except ValueError:
        return None


def _raw(strava_id: str | None, raw_dir: Path = RAW) -> dict:
    if not strava_id:
        return {}
    p = raw_dir / f"strava_{strava_id}.json"
    try:
        return json.loads(p.read_text()) if p.exists() else {}
    except (OSError, ValueError):
        return {}


def _has_gps_streams(conn, aid: str) -> bool:
    try:
        return conn.execute("SELECT COUNT(*) FROM activity_streams WHERE activity_id=? AND stream_type IN "
                            "('directlatitude','directlongitude')", (aid,)).fetchone()[0] == 2
    except sqlite3.OperationalError:
        return False


def strava_tracks(conn, raw_dir: Path = RAW) -> list[dict]:
    """Garmin rows carrying Strava's (longer) track but the watch's short distance."""
    out = []
    for a in conn.execute("""SELECT * FROM activities WHERE source='garmin' AND strava_id IS NOT NULL
                             AND polyline IS NOT NULL AND polyline != '' ORDER BY date"""):
        if is_indoor(a["activity_type"]) or _has_gps_streams(conn, a["id"]):
            continue
        track_km = length_m(decode(a["polyline"])) / 1000
        stored_km = (a["distance_meters"] or 0) / 1000
        if track_km < stored_km + MIN_GAP_KM or track_km < stored_km * MIN_RATIO:
            continue
        raw = _raw(a["strava_id"], raw_dir)
        dist_m = raw.get("distance") or track_km * 1000
        start = _t(a["start_time"])
        # the watch's other pieces of the same ride: same day and sport, starting after this one, within the ride
        span = raw.get("elapsed_time") or (a["duration_seconds"] or 0) * (dist_m / max(a["distance_meters"] or 1, 1))
        parts = []
        if start:
            for p in conn.execute("""SELECT * FROM activities WHERE source='garmin' AND date=? AND id != ?
                                     ORDER BY start_time""", (a["date"], a["id"])):
                ps = _t(p["start_time"])
                if ps and sport_of(p["activity_type"]) == sport_of(a["activity_type"]) and not is_indoor(p["activity_type"]) \
                        and start < ps <= start + timedelta(seconds=span):
                    parts.append(p)
        out.append({"id": a["id"], "date": a["date"], "name": a["name"], "stored_km": round(stored_km, 1),
                    "track_km": round(track_km, 1), "from_raw": bool(raw), "distance_m": dist_m,
                    "moving_s": raw.get("moving_time") or (None if parts else a["moving_time_seconds"]),
                    "elapsed_s": raw.get("elapsed_time"),
                    "climb_m": raw.get("total_elevation_gain"),
                    "parts": [{"id": p["id"], "km": round((p["distance_meters"] or 0) / 1000, 1),
                               "moving_s": p["moving_time_seconds"], "elapsed_s": p["duration_seconds"],
                               "climb_m": p["elevation_gain_meters"]} for p in parts]})
    return out


def unlinked_copies(conn) -> list[dict]:
    """Strava rows that are the same ride as a Garmin row the sync didn't link."""
    linked = {r[0] for r in conn.execute("SELECT strava_id FROM activities WHERE strava_id IS NOT NULL")}
    out = []
    for s in conn.execute("SELECT * FROM activities WHERE source='strava' ORDER BY date"):
        sid = s["id"][len("strava_"):]
        if sid in linked:
            continue
        ss = _t(s["start_time"])
        for g in conn.execute("SELECT * FROM activities WHERE source='garmin' AND date=? AND strava_id IS NULL", (s["date"],)):
            if sport_of(g["activity_type"]) != sport_of(s["activity_type"]):
                continue
            gs = _t(g["start_time"])
            close = ss and gs and abs((ss - gs).total_seconds()) <= TWIN_START_S
            sd, gd = s["distance_meters"] or 0, g["distance_meters"] or 0
            same = sd and gd and abs(sd - gd) / max(sd, gd) <= TWIN_DIST
            if close and same:
                out.append({"strava": s["id"], "garmin": g["id"], "date": s["date"], "km": round(gd / 1000, 1), "strava_id": sid})
                linked.add(sid)
                break
    return out


def apply(conn, fixes: list[dict], links: list[dict]) -> None:
    from domains.coll.rides import absorb
    from domains.health.activity_dates import ensure_tables
    ensure_tables(conn)
    for f in fixes:
        moving = f["moving_s"]
        if moving is None and f["parts"]:
            ms = [p["moving_s"] for p in f["parts"]]
            base = conn.execute("SELECT moving_time_seconds FROM activities WHERE id=?", (f["id"],)).fetchone()[0]
            moving = (base or 0) + sum(m or 0 for m in ms) if base or any(ms) else None
        elapsed = f["elapsed_s"]
        if elapsed is None and f["parts"]:
            base = conn.execute("SELECT duration_seconds FROM activities WHERE id=?", (f["id"],)).fetchone()[0]
            elapsed = (base or 0) + sum(p["elapsed_s"] or 0 for p in f["parts"])
        climb = f["climb_m"]
        if climb is None and f["parts"]:
            base = conn.execute("SELECT elevation_gain_meters FROM activities WHERE id=?", (f["id"],)).fetchone()[0]
            climb = (base or 0) + sum(p["climb_m"] or 0 for p in f["parts"])
        conn.execute("""UPDATE activities SET distance_meters = ?,
                               moving_time_seconds = COALESCE(?, moving_time_seconds),
                               duration_seconds = COALESCE(?, duration_seconds),
                               elevation_gain_meters = MAX(COALESCE(elevation_gain_meters, 0), COALESCE(?, 0)),
                               updated_at = strftime('%Y-%m-%dT%H:%M:%SZ','now')
                        WHERE id = ?""", (f["distance_m"], moving, elapsed, climb, f["id"]))
        for p in f["parts"]:
            raw = conn.execute("SELECT raw_payload FROM activities WHERE id=?", (p["id"],)).fetchone()
            conn.execute("INSERT OR REPLACE INTO activity_duplicates (dropped_id, kept_id, raw_payload) VALUES (?,?,?)",
                         (p["id"], f["id"], raw[0] if raw else None))
            absorb(conn, p["id"], f["id"])
    for link in links:
        conn.execute("UPDATE activities SET strava_id = ? WHERE id = ? AND strava_id IS NULL", (link["strava_id"], link["garmin"]))
    conn.commit()


def main() -> None:
    from infrastructure.db.connection import get_connection
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    conn = get_connection()
    fixes, links = strava_tracks(conn), unlinked_copies(conn)
    for f in fixes:
        parts = " + ".join(f"{p['id']} ({p['km']} km)" for p in f["parts"])
        print(f"{f['date']}  {f['id']}  {f['name']}: {f['stored_km']} km → {round(f['distance_m'] / 1000, 1)} km "
              f"({'Strava raw' if f['from_raw'] else 'track length'}){'  merging ' + parts if parts else ''}")
    for link in links:
        print(f"{link['date']}  {link['strava']} is the same ride as {link['garmin']} ({link['km']} km) — linked, counted once")
    if not fixes and not links:
        print("Nothing to repair")
    elif args.apply:
        apply(conn, fixes, links)
        print(f"\nRepaired {len(fixes)} rides, linked {len(links)} Strava copies")
    else:
        print("\nDry run — add --apply to write it")


if __name__ == "__main__":
    main()
