"""
Read-only query helpers for the locations domain.
The locations.db was imported from Google Maps Timeline via miquelOS/maps_import.py
and geocoded via geocode_places.py (4,058 place names, visits 2014 → present).

All functions return plain dicts suitable for JSON serialisation.
"""

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path

_DB = Path(__file__).parents[2] / "infrastructure" / "db" / "locations.db"
_DAYBOOK_DB = Path(__file__).parents[2] / "infrastructure" / "db" / "daybook.db"

_CITY_NORM: dict[str, str] = {
    "Palma de Mallorca": "Palma",
    "Palma de Mallorca (Palma)": "Palma",
    "Sigtuna kommun": "Stockholm Arlanda",
    "San Miguel de Abona": "Tenerife Sur",
    "Granadilla de Abona": "Tenerife Sur",
}


def _norm_city(city: str | None) -> str | None:
    if city is None:
        return None
    return _CITY_NORM.get(city, city)


def _conn() -> sqlite3.Connection:
    con = sqlite3.connect(_DB)
    con.row_factory = sqlite3.Row
    return con


def visits_for_date(date: str) -> list[dict]:
    """Return all visits (with geocoded place name) for a given date."""
    con = _conn()
    rows = con.execute(
        """
        SELECT  v.start_time, v.end_time, v.semantic_type,
                v.lat, v.lng,
                p.name       AS place_name,
                p.city       AS city,
                p.country    AS country,
                p.address    AS address
        FROM    visits v
        LEFT JOIN place_names p ON p.place_id = v.place_id
        WHERE   v.date = ?
        ORDER BY v.start_time
        """,
        (date,),
    ).fetchall()
    con.close()
    return [dict(r) for r in rows]


def movements_for_date(date: str) -> list[dict]:
    """Return all movement segments for a given date."""
    con = _conn()
    rows = con.execute(
        """
        SELECT start_time, end_time, activity_type, distance_meters, probability
        FROM   movements
        WHERE  date = ?
        ORDER BY start_time
        """,
        (date,),
    ).fetchall()
    con.close()
    return [dict(r) for r in rows]


def location_summary_for_date(date: str) -> dict:
    """Single-object summary: unique cities visited + total distance moved."""
    con = _conn()
    result = _location_summary_with_conn(con, date)
    con.close()
    return result


def _location_summary_with_conn(con: sqlite3.Connection, date: str) -> dict:
    """Same as location_summary_for_date but reuses an existing connection.
    Overland tracks (geocode_city) are the primary source; Google visits are fallback."""
    # Primary: Overland tracks geocoded via Nominatim
    overland_rows = con.execute(
        """
        SELECT DISTINCT geocode_city AS city
        FROM   tracks
        WHERE  date = ?
          AND  geocode_city IS NOT NULL
        ORDER BY segment_start
        """,
        (date,),
    ).fetchall()

    cities = list(dict.fromkeys(_norm_city(r["city"]) for r in overland_rows if r["city"]))

    # Fallback: Google Maps visits (legacy data, pre-Overland)
    if not cities:
        cities_row = con.execute(
            """
            SELECT GROUP_CONCAT(DISTINCT p.city) AS cities
            FROM   visits v
            LEFT JOIN place_names p ON p.place_id = v.place_id
            WHERE  v.date = ?
            """,
            (date,),
        ).fetchone()
        cities_raw = cities_row["cities"] if cities_row and cities_row["cities"] else ""
        cities = [_norm_city(c.strip()) for c in cities_raw.split(",") if c.strip()] if cities_raw else []

    dist_row = con.execute(
        "SELECT COALESCE(SUM(distance_meters), 0) FROM movements WHERE date = ?",
        (date,),
    ).fetchone()

    return {
        "cities": cities,
        "total_distance_meters": round(dist_row[0] or 0, 1),
    }


def location_data_for_date(date: str) -> tuple[dict, list[dict]]:
    """Return (summary, visits) for a date in a single connection."""
    con = _conn()
    summary = _location_summary_with_conn(con, date)
    visit_rows = con.execute(
        """
        SELECT  v.start_time, v.end_time, v.semantic_type,
                v.lat, v.lng,
                p.name       AS place_name,
                p.city       AS city,
                p.country    AS country,
                p.address    AS address
        FROM    visits v
        LEFT JOIN place_names p ON p.place_id = v.place_id
        WHERE   v.date = ?
        ORDER BY v.start_time
        """,
        (date,),
    ).fetchall()
    con.close()
    return summary, [dict(r) for r in visit_rows]


def _parse_iso(s: str) -> datetime:
    """Segment timestamps are UTC ('...Z' or '+00:00'). Returns a *naive*
    datetime representing UTC (tzinfo stripped) so it compares cleanly
    against the naive-UTC activity windows below — mixing aware and naive
    datetimes raises TypeError instead of comparing."""
    return datetime.fromisoformat(s.replace("Z", "+00:00")).replace(tzinfo=None)


def _activities_for_date(date: str) -> list[tuple[datetime, datetime, str | None]]:
    """(start, end, activity_type) windows for Garmin/Strava activities on a
    date — authoritative exercise mode (run/ride/hike/walk/swim/...), used to
    label GPS track segments instead of guessing from speed alone.

    activities.start_time is naive *local* wall-clock time (no timezone), so
    it's converted to naive UTC using the day's captured utc_offset_min —
    the same convention domains/health/stress_context.py uses to reconcile
    local activity/wellness times against UTC GPS timestamps.
    """
    con = sqlite3.connect(_DAYBOOK_DB)
    con.row_factory = sqlite3.Row
    try:
        off_row = con.execute(
            "SELECT utc_offset_min FROM wellness_daily WHERE date = ?", (date,)
        ).fetchone()
        off_min = off_row["utc_offset_min"] if off_row and off_row["utc_offset_min"] is not None else 0
        rows = con.execute(
            "SELECT activity_type, start_time, duration_seconds FROM activities "
            "WHERE date = ? AND start_time IS NOT NULL",
            (date,),
        ).fetchall()
    except sqlite3.OperationalError:
        return []
    finally:
        con.close()

    out = []
    for r in rows:
        try:
            local_start = datetime.fromisoformat(str(r["start_time"]).replace("Z", "+00:00"))
            if local_start.tzinfo:          # some sources store an offset: that's already exact → naive UTC
                start = local_start.astimezone(timezone.utc).replace(tzinfo=None)
            else:
                start = local_start - timedelta(minutes=off_min)
        except (ValueError, TypeError):
            continue
        end = start + timedelta(seconds=r["duration_seconds"] or 0)
        out.append((start, end, r["activity_type"]))
    return out


@lru_cache(maxsize=1)
def _home_places() -> tuple[tuple[str, float, float, float], ...]:
    """Every named home (label, lat, lng, radius_km) from the home_places
    table. GPS points within a home's radius get relabeled with that home's
    name instead of a scatter of neighbouring-street names. Every point is
    checked against ALL homes regardless of date, so visiting the Barcelona
    family home during the Mallorca era still reads "Casa Barcelona Pares".
    Cached per process — call `_home_places.cache_clear()` after an edit."""
    con = sqlite3.connect(_DAYBOOK_DB)
    con.row_factory = sqlite3.Row
    try:
        rows = con.execute("SELECT label, lat, lng, radius_m FROM home_places").fetchall()
        return tuple((r["label"], r["lat"], r["lng"], (r["radius_m"] or 70) / 1000.0) for r in rows)
    except sqlite3.OperationalError:
        return ()
    finally:
        con.close()


def _haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    from math import radians, sin, cos, sqrt, atan2
    R = 6371.0
    dlat, dlng = radians(lat2 - lat1), radians(lng2 - lng1)
    a = sin(dlat / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(dlng / 2) ** 2
    return R * 2 * atan2(sqrt(a), sqrt(1 - a))


# Overland's on-device Core Motion classification per ping (a JSON array,
# sometimes several at once e.g. ["driving","stationary"]). Priority order
# when several apply to one window — most specific/confident first.
_MOTION_PRIORITY = ["cycling", "running", "walking", "driving", "stationary"]

# Day-level tags (domains/locations "matching it with the tags" — CLAUDE.md
# tags convention) that disambiguate Overland's generic "driving" bucket,
# which can't tell car/bus/scooter/train apart on its own.
_TRANSPORT_TAG_SLUGS = {"motorcycle": "scooter", "car_drive": "car"}


def _motion_events(con: sqlite3.Connection, date: str) -> list[tuple[datetime, list[str]]]:
    """(time, motion_labels) for each raw Overland ping with motion data on a
    date — used to label GPS track segments by actual on-device sensor
    classification instead of guessing from speed alone."""
    import json as _json

    try:
        rows = con.execute(
            "SELECT recorded_at, motion FROM overland_locations "
            "WHERE date = ? AND motion IS NOT NULL AND motion != '[]'",
            (date,),
        ).fetchall()
    except sqlite3.OperationalError:
        return []

    out = []
    for r in rows:
        try:
            labels = _json.loads(r["motion"])
        except (TypeError, ValueError):
            continue
        if not labels:
            continue
        try:
            t = _parse_iso(r["recorded_at"])
        except (ValueError, AttributeError):
            continue
        out.append((t, labels))
    out.sort(key=lambda x: x[0])
    return out


def _day_transport_hint(date: str) -> str | None:
    """"car" / "scooter" if the day is tagged with exactly one of them
    (Scooter ride / Car drive) — None if neither or both, so an ambiguous
    day falls back to the generic "vehicle" label rather than guessing."""
    con = sqlite3.connect(_DAYBOOK_DB)
    con.row_factory = sqlite3.Row
    try:
        rows = con.execute(
            """SELECT t.slug FROM day_tags dt JOIN tags t ON t.id = dt.tag_id
               WHERE dt.date = ? AND t.slug IN ('motorcycle', 'car_drive')""",
            (date,),
        ).fetchall()
    except sqlite3.OperationalError:
        return None
    finally:
        con.close()
    found = {_TRANSPORT_TAG_SLUGS[r["slug"]] for r in rows}
    return found.pop() if len(found) == 1 else None


def tracks_for_date(date: str) -> list[dict]:
    """Return GPS track segments for a date as GeoJSON-ready dicts.

    Each segment is enriched with the best available place label:
    1. visit place_name (street/venue level, from the visits+place_names tables,
       matched by time overlap) — most descriptive
    2. visit semantic_type (Home / Work) if present
    3. Fallback to the track's own geocode_name / geocode_city (district level)

    Each segment also carries:
    - `activity_type` when it overlaps a logged Garmin/Strava activity
      (run/ride/hike/walk/swim/...) — authoritative exercise mode.
    - `motion` — Overland's on-device Core Motion classification
      (walking/running/cycling/driving/stationary) when no activity applies;
      "driving" is refined to "car"/"scooter" using the day's Car
      drive/Scooter ride tag when exactly one of them is set.
    These let the map color the route by an actual detected mode instead of
    guessing from speed alone (speed is still the last-resort fallback).

    Points within a named home's radius (home_places table) are relabeled
    with that home's name (e.g. "Casa Mallorca"), semantic_type "Home",
    instead of their raw reverse-geocoded street name — GPS jitter right
    around a house otherwise surfaces as several different neighboring-
    street "places". All homes are checked, not just the active one.
    """
    import json as _json

    activities = _activities_for_date(date)
    transport_hint = _day_transport_hint(date)

    def best_activity(seg_start: str, seg_end: str) -> str | None:
        try:
            s, e = _parse_iso(seg_start), _parse_iso(seg_end)
        except (ValueError, AttributeError):
            return None
        for a_start, a_end, a_type in activities:
            if a_start <= e and a_end >= s:
                return a_type
        return None

    con = _conn()
    rows = con.execute(
        """
        SELECT *
        FROM   tracks
        WHERE  date = ?
        ORDER BY segment_start
        """,
        (date,),
    ).fetchall()

    # Load all visits for this date once, for time-overlap enrichment
    visit_rows = con.execute(
        """
        SELECT v.start_time, v.end_time, v.semantic_type,
               p.name AS place_name, p.city, p.country
        FROM   visits v
        LEFT JOIN place_names p ON p.place_id = v.place_id
        WHERE  v.date = ?
        ORDER BY v.start_time
        """,
        (date,),
    ).fetchall()
    motion_events = _motion_events(con, date)
    con.close()

    def best_motion(seg_start: str, seg_end: str) -> str | None:
        try:
            s, e = _parse_iso(seg_start), _parse_iso(seg_end)
        except (ValueError, AttributeError):
            return None
        window = timedelta(seconds=90)
        seen: set[str] = set()
        for t, labels in motion_events:
            if s - window <= t <= e + window:
                seen.update(labels)
        for p in _MOTION_PRIORITY:
            if p not in seen:
                continue
            if p == "driving" and transport_hint:
                return transport_hint
            return p
        return None

    homes = _home_places()

    def home_of(pts: list[dict]) -> tuple[str, float, float] | None:
        """The home this segment is AT: its middle point (where its name was geocoded) inside the
        radius, or most of its points. Starting at home and driving off isn't being at home — old
        2-hour Timeline blocks read 'Casa …' 18 km away when only their first point was checked."""
        if not pts:
            return None
        mid = pts[len(pts) // 2]
        for label, hlat, hlng, hrad_km in homes:
            inside = sum(_haversine_km(p["lat"], p["lng"], hlat, hlng) <= hrad_km for p in pts)
            if _haversine_km(mid["lat"], mid["lng"], hlat, hlng) <= hrad_km or inside * 2 > len(pts):
                return label, hlat, hlng
        return None

    visits = [dict(r) for r in visit_rows]

    def best_label(seg_start: str, seg_end: str) -> dict:
        # Find any visit whose window overlaps this track segment
        for v in visits:
            if v["start_time"] <= seg_end and v["end_time"] >= seg_start:
                return {
                    "place_name": v["place_name"],
                    "semantic_type": v["semantic_type"],
                    "city": v["city"],
                    "country": v["country"],
                }
        return {}

    result = []
    for r in rows:
        pts = _json.loads(r["points_json"])
        enrich = best_label(r["segment_start"], r["segment_end"])
        place_name = enrich.get("place_name") or r["geocode_name"]
        semantic_type = enrich.get("semantic_type")
        # where the name belongs on the map: the middle point (what the geocoder named), or the home
        anchor = [pts[len(pts) // 2]["lng"], pts[len(pts) // 2]["lat"]] if pts else None
        hl = home_of(pts)
        if hl:
            place_name, semantic_type = hl[0], "Home"
            anchor = [hl[2], hl[1]]
        passing = bool(r["passing"]) if "passing" in r.keys() else False
        if passing:                                   # driven past, not a place (passing.py)
            place_name, semantic_type = None, None
        result.append({
            "segment_start": r["segment_start"],
            "segment_end": r["segment_end"],
            "place_name": place_name,
            "semantic_type": semantic_type,
            "city": enrich.get("city") or r["geocode_city"],
            "country": enrich.get("country") or r["geocode_country"],
            "activity_type": best_activity(r["segment_start"], r["segment_end"]),
            "motion": best_motion(r["segment_start"], r["segment_end"]),
            "passing": passing,
            "anchor": anchor,
            "coordinates": [[p["lng"], p["lat"]] for p in pts],
        })
    return result


def on_this_day_locations(month_day: str) -> list[dict]:
    """
    Return cities visited on the same month-day in previous years.
    month_day format: MM-DD
    """
    con = _conn()
    rows = con.execute(
        """
        SELECT  v.date,
                p.city,
                p.country,
                p.name AS place_name,
                v.semantic_type
        FROM    visits v
        LEFT JOIN place_names p ON p.place_id = v.place_id
        WHERE   substr(v.date, 6, 5) = ?
          AND   p.city IS NOT NULL
        ORDER BY v.date DESC
        """,
        (month_day,),
    ).fetchall()
    con.close()
    return [dict(r) for r in rows]


def slept_at(dates: list[str]) -> dict[str, dict]:
    """date → {"place", "city", "home"}: where the night was spent — the day's last fix (the last
    stop's last point, else the last visit), named after the home it falls in ("Casa Mallorca"),
    else its city. Passing pings (driven past) don't count. Dates with no GPS are left out."""
    if not dates:
        return {}
    homes = _home_places()
    out: dict[str, dict] = {}
    con = _conn()
    try:
        has_passing = any(c["name"] == "passing" for c in con.execute("PRAGMA table_info(tracks)"))
        not_passing = "AND COALESCE(passing, 0) = 0" if has_passing else ""
        for d in dates:
            fix = None
            r = con.execute(f"""SELECT points_json, geocode_city, geocode_country FROM tracks
                                WHERE date = ? {not_passing} ORDER BY segment_end DESC LIMIT 1""", (d,)).fetchone()
            if r:
                pts = json.loads(r["points_json"] or "[]")
                if pts:
                    fix = (pts[-1]["lat"], pts[-1]["lng"], r["geocode_city"], r["geocode_country"])
            if fix is None:
                v = con.execute("""SELECT v.lat, v.lng, p.city, p.country FROM visits v
                                   LEFT JOIN place_names p ON p.place_id = v.place_id
                                   WHERE v.date = ? AND v.lat IS NOT NULL AND v.lat != 0
                                   ORDER BY COALESCE(v.end_time, v.start_time) DESC LIMIT 1""", (d,)).fetchone()
                if v:
                    fix = (v["lat"], v["lng"], v["city"], v["country"])
            if fix is None:
                continue
            lat, lng, city, country = fix
            home = next((label for label, hlat, hlng, hrad in homes
                         if _haversine_km(lat, lng, hlat, hlng) <= max(hrad, 0.3)), None)   # night drift
            city = _norm_city(city)
            if home or city:
                out[d] = {"place": home or city, "city": city, "country": country, "home": bool(home)}
    finally:
        con.close()
    return out
