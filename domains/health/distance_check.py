"""
Rides and runs whose stored distance disagrees with their own GPS track.

`distance_meters` comes from Garmin / Strava's summary; the track (streams, else the summary polyline)
is what the maps and "new km" use. When the two differ a lot — a watch that lost GPS, a ride saved in
two parts, a Strava upload with a cropped summary — every total that sums distances is off.

    python -m domains.health.distance_check [--year 2024] [--min-gap-km 5]
"""

from __future__ import annotations

import argparse

from domains.health.activity_analysis import is_indoor, sport_of
from domains.health.geo import activity_track, length_m
from infrastructure.db.connection import get_connection


def check(conn, year: str | None = None, min_gap_km: float = 5.0) -> list[dict]:
    where, args = "", []
    if year:
        where, args = "AND date LIKE ?", [f"{year}%"]
    out = []
    for a in conn.execute(f"""SELECT id, date, source, strava_id, name, activity_type, distance_meters,
                                     moving_time_seconds, duration_seconds, polyline
                              FROM activities WHERE polyline IS NOT NULL AND polyline != '' {where} ORDER BY date""", args):
        if sport_of(a["activity_type"]) not in ("ride", "run", "hike") or is_indoor(a["activity_type"]):
            continue
        track_km = length_m(activity_track(conn, a["id"], a["polyline"])) / 1000
        stored_km = (a["distance_meters"] or 0) / 1000
        if abs(track_km - stored_km) >= min_gap_km:
            same_day = conn.execute("SELECT id, source, round(distance_meters / 1000.0, 1) km FROM activities "
                                    "WHERE date = ? AND id != ?", (a["date"], a["id"])).fetchall()
            out.append({"id": a["id"], "date": a["date"], "source": a["source"], "strava_id": a["strava_id"],
                        "name": a["name"], "type": a["activity_type"], "stored_km": round(stored_km, 1),
                        "track_km": round(track_km, 1), "moving_s": a["moving_time_seconds"], "elapsed_s": a["duration_seconds"],
                        "same_day": [dict(r) for r in same_day]})
    return out


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--year")
    p.add_argument("--min-gap-km", type=float, default=5.0)
    args = p.parse_args()
    conn = get_connection()
    rows = check(conn, args.year, args.min_gap_km)
    for r in rows:
        print(f"{r['date']}  {r['id']:<22} {r['source']:<7} stored {r['stored_km']:>6} km  track {r['track_km']:>6} km  "
              f"moving {r['moving_s']}s elapsed {r['elapsed_s']}s  {r['type']}  {r['name']}")
        for s in r["same_day"]:
            print(f"            same day: {s['id']} ({s['source']}, {s['km']} km)")
    print(f"\n{len(rows)} activities whose distance is ≥ {args.min_gap_km} km off their track")


if __name__ == "__main__":
    main()
