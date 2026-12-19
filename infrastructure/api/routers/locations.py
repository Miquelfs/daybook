import asyncio
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request
from pydantic import BaseModel

from domains.locations.country_names import to_english
from domains.locations.flight_filter import cleanup_flight_points, is_airborne
from domains.locations.locations_query import tracks_for_date
from domains.locations.regions import catalan_cities, region_for
from domains.locations.tz_lookup import local_date_for_point

router = APIRouter(prefix="/locations", tags=["locations"])

_DB = Path(__file__).parents[3] / "infrastructure" / "db" / "locations.db"

# Normalize city names that Nominatim returns inconsistently
_CITY_NORM: dict[str, str] = {
    "Palma de Mallorca": "Palma",
    "Palma de Mallorca (Palma)": "Palma",
    # Sigtuna kommun is the municipality — keep as Stockholm Arlanda for clarity
    "Sigtuna kommun": "Stockholm Arlanda",
    # Tenerife airport municipalities — both map to the airport area
    "San Miguel de Abona": "Tenerife Sur",
    "Granadilla de Abona": "Tenerife Sur",
}


def _en(country: str | None) -> str | None:
    return to_english(country)


def _norm_city(city: str | None) -> str | None:
    if city is None:
        return None
    return _CITY_NORM.get(city, city)


def _conn() -> sqlite3.Connection:
    con = sqlite3.connect(_DB)
    con.row_factory = sqlite3.Row
    return con


# ── Tracks (GPS paths) ────────────────────────────────────────────────────────

@router.get("/heatmap")
def get_heatmap(year: int | None = None):
    """
    Return all visit coordinates as a flat array of [lat, lng, weight] for
    Leaflet.heat.  Weight = visit probability (0-1).  Optionally filter by year.
    Also returns country + city rollups for the stats panel.
    """
    con = _conn()

    year_clause_v = "AND substr(v.date,1,4) = ?" if year else ""
    year_clause_t = "AND substr(t.date,1,4) = ?" if year else ""
    params: tuple = (str(year),) if year else ()

    # Heat points: visits (Google Maps legacy) + Overland tracks midpoints
    points = con.execute(
        f"""
        SELECT lat, lng, w FROM (
            SELECT v.lat, v.lng, COALESCE(v.probability, 0.5) as w
            FROM   visits v
            WHERE  v.lat IS NOT NULL AND v.lng IS NOT NULL
                   AND v.lat != 0 AND v.lng != 0
                   {year_clause_v}
            UNION ALL
            SELECT json_extract(t.points_json, '$[0].lat') as lat,
                   json_extract(t.points_json, '$[0].lng') as lng,
                   0.4 as w
            FROM   tracks t
            WHERE  t.geocode_city IS NOT NULL
                   {year_clause_t}
        )
        WHERE lat IS NOT NULL AND lng IS NOT NULL
        """,
        params + params,
    ).fetchall()

    # Country rollup: visits + tracks
    countries = con.execute(
        f"""
        SELECT country, COUNT(DISTINCT date) as days FROM (
            SELECT p.country, substr(v.date,1,10) as date
            FROM   visits v
            LEFT JOIN place_names p ON p.place_id = v.place_id
            WHERE  p.country IS NOT NULL {year_clause_v}
            UNION
            SELECT t.geocode_country as country, substr(t.date,1,10) as date
            FROM   tracks t
            WHERE  t.geocode_country IS NOT NULL {year_clause_t}
        )
        GROUP BY country
        ORDER BY days DESC
        """,
        params + params,
    ).fetchall()

    # City rollup: visits + tracks (top 40)
    cities = con.execute(
        f"""
        SELECT city, country, COUNT(DISTINCT date) as days FROM (
            SELECT p.city, p.country, substr(v.date,1,10) as date
            FROM   visits v
            LEFT JOIN place_names p ON p.place_id = v.place_id
            WHERE  p.city IS NOT NULL {year_clause_v}
            UNION
            SELECT t.geocode_city as city, t.geocode_country as country, substr(t.date,1,10) as date
            FROM   tracks t
            WHERE  t.geocode_city IS NOT NULL {year_clause_t}
        )
        GROUP BY city, country
        ORDER BY days DESC
        LIMIT 40
        """,
        params + params,
    ).fetchall()

    # Available years: union both sources
    years = con.execute(
        """SELECT DISTINCT y FROM (
               SELECT substr(date,1,4) as y FROM visits
               UNION
               SELECT substr(date,1,4) as y FROM tracks WHERE geocode_city IS NOT NULL
           ) ORDER BY y DESC"""
    ).fetchall()

    # Distinct days with any location data — per-country day counts overlap
    # (one day can touch several countries), so summing them double-counts.
    distinct_days = con.execute(
        f"""SELECT COUNT(DISTINCT date) AS n FROM (
                SELECT substr(v.date,1,10) AS date FROM visits v
                WHERE v.lat IS NOT NULL {year_clause_v}
                UNION
                SELECT substr(t.date,1,10) AS date FROM tracks t
                WHERE t.geocode_city IS NOT NULL {year_clause_t}
            )""",
        params + params,
    ).fetchone()["n"]

    con.close()

    # Aggregate after translating country names so "España" and "Spain" merge
    country_totals: dict[str, int] = {}
    for r in countries:
        name = _en(r["country"]) or r["country"]
        country_totals[name] = country_totals.get(name, 0) + r["days"]
    sorted_countries = sorted(country_totals.items(), key=lambda x: -x[1])

    city_totals: dict[tuple, int] = {}
    for r in cities:
        city = _norm_city(r["city"]) or r["city"]
        country = _en(r["country"]) or r["country"]
        key = (city, country)
        city_totals[key] = city_totals.get(key, 0) + r["days"]
    sorted_cities = sorted(city_totals.items(), key=lambda x: -x[1])
    catalan = _catalan()

    return {
        "points": [[r["lat"], r["lng"], round(float(r["w"]), 2)] for r in points],
        "countries": [{"country": name, "days": days} for name, days in sorted_countries],
        "cities": [{"city": city, "country": country, "days": days, "region": region_for(country, [city], catalan)}
                   for (city, country), days in sorted_cities[:40]],
        "years": [r["y"] for r in years],
        "distinct_days": distinct_days,
    }


@router.get("/tracks/{date_str}")
def get_tracks(date_str: str):
    """GeoJSON FeatureCollection of GPS track segments for a date.

    Segments with 1 point are returned as Point features (stop markers);
    segments with 2+ points are returned as LineString features (paths).
    This handles sparse Overland updates where most pings are single-point.
    """
    segments = tracks_for_date(date_str)
    features = []
    for seg in segments:
        coords = seg["coordinates"]
        if not coords:
            continue
        props = {
            "segment_start": seg["segment_start"],
            "segment_end": seg["segment_end"],
            "place_name": seg["place_name"],
            "semantic_type": seg["semantic_type"],
            "city": seg["city"],
            "country": seg["country"],
            "activity_type": seg["activity_type"],
            "motion": seg["motion"],
            "passing": seg.get("passing", False),
            "anchor": seg.get("anchor"),
        }
        if len(coords) >= 2:
            geometry = {"type": "LineString", "coordinates": coords}
        else:
            geometry = {"type": "Point", "coordinates": coords[0]}
        features.append({"type": "Feature", "geometry": geometry, "properties": props})
    raw = raw_line(date_str)
    if raw:
        features.append(raw)
    # runs / rides the watch recorded while the phone stayed home: their own line, never joined to the route
    from domains.locations.activity_routes import features as _activity_routes
    try:
        features.extend(_activity_routes(date_str, features))
    except Exception as e:                       # noqa: BLE001 — the map never fails on it
        print(f"[tracks] activity routes {date_str}: {e}")
    return {"type": "FeatureCollection", "features": features}


RAW_STEP_M = 40      # today's unprocessed pings: a point every ~40 m is plenty to draw the way


def raw_line(date_str: str) -> dict | None:
    """Points Overland sent that tonight's processing hasn't turned into tracks yet, as one plain
    line (no places, no markers) — so today's route shows during the day."""
    import math
    db = Path(__file__).parents[3] / "infrastructure" / "db" / "locations.db"
    if not db.exists():
        return None
    con = sqlite3.connect(db, timeout=10)
    try:
        rows = con.execute("SELECT recorded_at, lat, lng FROM overland_locations WHERE date=? AND processed=0 "
                           "ORDER BY recorded_at", (date_str,)).fetchall()
    except sqlite3.OperationalError:
        return None
    finally:
        con.close()
    coords, last = [], None
    for _, lat, lng in rows:
        if last is not None:
            dy = (lat - last[1]) * 111_320
            dx = (lng - last[0]) * 111_320 * math.cos(math.radians(lat))
            if math.hypot(dx, dy) < RAW_STEP_M:
                continue
        last = (lng, lat)
        coords.append([lng, lat])
    if rows and (not coords or coords[-1] != [rows[-1][2], rows[-1][1]]):
        coords.append([rows[-1][2], rows[-1][1]])
    if len(coords) < 2:
        return None
    return {"type": "Feature", "geometry": {"type": "LineString", "coordinates": coords},
            "properties": {"segment_start": rows[0][0], "segment_end": rows[-1][0], "place_name": None,
                           "semantic_type": None, "city": None, "country": None, "activity_type": None,
                           "motion": None, "passing": True, "raw": True}}


@router.get("/tracks-range")
def get_tracks_range(start: str, end: str):
    """Combined GeoJSON of GPS track segments across a date range (inclusive).
    Used by the trip detail view to draw the whole trip on one map."""
    try:
        d0 = datetime.fromisoformat(start).date()
        d1 = datetime.fromisoformat(end).date()
    except ValueError:
        raise HTTPException(status_code=422, detail="start and end must be YYYY-MM-DD")
    if d1 < d0:
        d0, d1 = d1, d0
    from datetime import timedelta as _td
    features = []
    cur = d0
    while cur <= d1:
        iso = cur.isoformat()
        for seg in tracks_for_date(iso):
            coords = seg["coordinates"]
            if not coords:
                continue
            props = {
                "date": iso,
                "segment_start": seg["segment_start"],
                "segment_end": seg["segment_end"],
                "place_name": seg["place_name"],
                "semantic_type": seg["semantic_type"],
                "city": seg["city"],
                "country": seg["country"],
                "activity_type": seg["activity_type"],
                "motion": seg["motion"],
                "passing": seg.get("passing", False),
                "anchor": seg.get("anchor"),
            }
            geometry = (
                {"type": "LineString", "coordinates": coords}
                if len(coords) >= 2
                else {"type": "Point", "coordinates": coords[0]}
            )
            features.append({"type": "Feature", "geometry": geometry, "properties": props})
        cur += _td(days=1)
    return {"type": "FeatureCollection", "features": features}


# ── Manual transport-mode overrides ────────────────────────────────────────────
# Auto-detection (activity_type / Overland motion / speed) is a best guess;
# this lets a route leg be corrected by hand — the override always wins.

_MODE_OVERRIDE_DDL = """CREATE TABLE IF NOT EXISTS location_mode_overrides (
    date       TEXT NOT NULL,
    leg_start  TEXT NOT NULL,
    leg_end    TEXT NOT NULL,
    mode       TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (date, leg_start, leg_end)
)"""

_VALID_MODES = {"run", "ride", "swim", "other_ex", "foot", "car", "scooter", "public_transport", "vehicle", "stationary"}


@router.get("/mode-overrides/{date_str}")
def get_mode_overrides(date_str: str):
    con = _daybook_conn()
    if not con.execute("SELECT name FROM sqlite_master WHERE name='location_mode_overrides'").fetchone():
        con.close()
        return []
    rows = con.execute(
        "SELECT leg_start, leg_end, mode FROM location_mode_overrides WHERE date = ?",
        (date_str,),
    ).fetchall()
    con.close()
    return [dict(r) for r in rows]


class ModeOverrideIn(BaseModel):
    date: str
    leg_start: str
    leg_end: str
    mode: str | None = None  # omit/null clears the override, reverting to auto-detection


@router.get("/home-places")
def get_home_places():
    con = _daybook_conn()
    try:
        rows = con.execute(
            "SELECT id, label, lat, lng, radius_m, note FROM home_places ORDER BY label"
        ).fetchall()
    except sqlite3.OperationalError:
        rows = []
    finally:
        con.close()
    return [dict(r) for r in rows]


class HomePlaceIn(BaseModel):
    id: int | None = None       # omit to create
    label: str | None = None
    lat: float | None = None
    lng: float | None = None
    radius_m: int | None = None
    note: str | None = None
    delete: bool = False


@router.post("/home-places")
def upsert_home_place(body: HomePlaceIn):
    """Create / adjust / delete a named home. Anchors seeded by migration are
    rough — this is how they get corrected (drag a pin, rename, retune radius)."""
    con = _daybook_conn()
    con.execute(
        """CREATE TABLE IF NOT EXISTS home_places (
            id INTEGER PRIMARY KEY AUTOINCREMENT, label TEXT NOT NULL UNIQUE,
            lat REAL NOT NULL, lng REAL NOT NULL, radius_m INTEGER NOT NULL DEFAULT 70,
            note TEXT, created_at TEXT NOT NULL DEFAULT (datetime('now')))"""
    )
    if body.delete and body.id is not None:
        con.execute("DELETE FROM home_places WHERE id = ?", (body.id,))
    elif body.id is not None:
        sets, vals = [], []
        for f in ("label", "lat", "lng", "radius_m", "note"):
            v = getattr(body, f)
            if v is not None:
                sets.append(f"{f} = ?")
                vals.append(v)
        if sets:
            con.execute(f"UPDATE home_places SET {', '.join(sets)} WHERE id = ?", (*vals, body.id))
    else:
        if not (body.label and body.lat is not None and body.lng is not None):
            con.close()
            raise HTTPException(422, "label, lat, lng required to create a home")
        con.execute(
            "INSERT OR REPLACE INTO home_places (label, lat, lng, radius_m, note) VALUES (?,?,?,?,?)",
            (body.label, body.lat, body.lng, body.radius_m or 70, body.note),
        )
    con.commit()
    con.close()
    try:
        from domains.locations.locations_query import _home_places
        _home_places.cache_clear()
    except Exception:
        pass
    return {"status": "ok"}


@router.post("/mode-overrides")
def set_mode_override(body: ModeOverrideIn):
    con = _daybook_conn()
    con.execute(_MODE_OVERRIDE_DDL)
    if body.mode is None:
        con.execute(
            "DELETE FROM location_mode_overrides WHERE date=? AND leg_start=? AND leg_end=?",
            (body.date, body.leg_start, body.leg_end),
        )
    else:
        if body.mode not in _VALID_MODES:
            con.close()
            raise HTTPException(422, f"Unknown mode {body.mode!r}")
        con.execute(
            "INSERT OR REPLACE INTO location_mode_overrides (date, leg_start, leg_end, mode) VALUES (?,?,?,?)",
            (body.date, body.leg_start, body.leg_end, body.mode),
        )
    con.commit()
    con.close()
    return {"status": "ok"}


# ── Location day summaries ────────────────────────────────────────────────────

@router.get("/summary/{date_str}")
def get_location_summary(date_str: str):
    """
    Pre-computed daily location summary from location_days table.
    Returns distance_meters, unique_places, top_place for a single date.
    """
    con = _conn()
    row = con.execute(
        """
        SELECT date, distance_meters, unique_places, top_place, top_place_city, computed_at
        FROM location_days
        WHERE date = ?
        """,
        (date_str,),
    ).fetchone()
    con.close()
    if row is None:
        return {"date": date_str, "distance_meters": 0, "unique_places": 0,
                "top_place": None, "top_place_city": None}
    return dict(row)


@router.get("/summary/range")
def get_location_summary_range(start: str, end: str):
    """
    Location summaries for a date range — used by correlations engine and Explore.
    Returns list of {date, distance_meters, unique_places, top_place, top_place_city}.
    """
    con = _conn()
    rows = con.execute(
        """
        SELECT date, distance_meters, unique_places, top_place, top_place_city
        FROM location_days
        WHERE date BETWEEN ? AND ?
        ORDER BY date
        """,
        (start, end),
    ).fetchall()
    con.close()
    return [dict(r) for r in rows]


@router.get("/movement/modes")
def get_movement_modes(year: int | None = None):
    """Movement by mode (on foot · run · bike · vehicle · flight) — totals, months, years, records."""
    from domains.locations.movement_modes import refresh, stats
    con = _conn()
    day_con = None
    try:
        try:
            day_con = sqlite3.connect(_DAYBOOK_DB)
        except sqlite3.Error:
            day_con = None
        refresh(con, day_con)
        return stats(con, year)
    finally:
        con.close()
        if day_con is not None:
            day_con.close()


@router.get("/movement/stats")
def get_movement_stats(year: int | None = None):
    """
    Aggregated movement stats from location_days.
    Returns: yearly totals, monthly totals, weekly totals (last 52 weeks),
    top distance days, and overall summary.
    """
    con = _conn()
    year_clause = "WHERE substr(date,1,4) = ?" if year else ""
    params: tuple = (str(year),) if year else ()

    # Check table exists
    tbl = con.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='location_days'"
    ).fetchone()
    if not tbl:
        con.close()
        return {"yearly": [], "monthly": [], "weekly": [], "top_days": [], "summary": {}}

    # Yearly totals
    yearly = con.execute(
        f"""
        SELECT substr(date,1,4) AS year,
               SUM(distance_meters) / 1000.0 AS total_km,
               AVG(distance_meters) / 1000.0 AS avg_km,
               MAX(distance_meters) / 1000.0 AS max_km,
               COUNT(*) AS days_with_data
        FROM location_days
        {year_clause}
        GROUP BY year ORDER BY year DESC
        """,
        params,
    ).fetchall()

    # Monthly totals (all time or filtered year)
    monthly = con.execute(
        f"""
        SELECT substr(date,1,7) AS month,
               SUM(distance_meters) / 1000.0 AS total_km,
               AVG(distance_meters) / 1000.0 AS avg_km,
               COUNT(*) AS days_with_data
        FROM location_days
        {year_clause}
        GROUP BY month ORDER BY month
        """,
        params,
    ).fetchall()

    # Weekly totals — last 104 weeks (2 years), for the bar chart
    weekly = con.execute(
        """
        SELECT
            strftime('%Y-W%W', date) AS week,
            MIN(date) AS week_start,
            SUM(distance_meters) / 1000.0 AS total_km,
            COUNT(*) AS days_with_data
        FROM location_days
        WHERE date >= date('now', '-104 weeks')
        GROUP BY week ORDER BY week
        """
    ).fetchall()

    # Top 10 highest-distance days
    top_days = con.execute(
        f"""
        SELECT date, distance_meters / 1000.0 AS km, unique_places, top_place, top_place_city
        FROM location_days
        {year_clause}
        ORDER BY distance_meters DESC
        LIMIT 10
        """,
        params,
    ).fetchall()

    # Overall summary
    summary_row = con.execute(
        f"""
        SELECT
            SUM(distance_meters) / 1000.0 AS total_km,
            AVG(distance_meters) / 1000.0 AS avg_km_per_day,
            MAX(distance_meters) / 1000.0 AS max_km,
            COUNT(*) AS days_tracked
        FROM location_days
        {year_clause}
        """,
        params,
    ).fetchone()

    con.close()

    return {
        "yearly":  [dict(r) for r in yearly],
        "monthly": [dict(r) for r in monthly],
        "weekly":  [dict(r) for r in weekly],
        "top_days": [dict(r) for r in top_days],
        "summary": dict(summary_row) if summary_row and summary_row["days_tracked"] else {},
    }


@router.get("/place-stats/day/{date_str}")
def get_place_stats_day(date_str: str):
    """Places / cities / countries on one day and which were first visits."""
    from domains.locations.place_stats import day
    con = _conn()
    try:
        return day(con, date_str)
    finally:
        con.close()


@router.get("/place-stats/month/{ym}")
def get_place_stats_month(ym: str):
    """One month: every new place / city / country and the day it was first visited."""
    from domains.locations.place_stats import month
    if not (len(ym) == 7 and ym[4] == "-"):
        raise HTTPException(status_code=422, detail="month must be YYYY-MM")
    con = _conn()
    try:
        return month(con, ym)
    finally:
        con.close()


@router.get("/place-stats/months")
def get_place_stats_months(year: int | None = None):
    """Per month (a year, or the last 12): places, cities, countries and how many were new."""
    from domains.locations.place_stats import months
    con = _conn()
    try:
        return months(con, year)
    finally:
        con.close()


@router.get("/top-places")
def get_top_places(limit: int = 30, year: int | None = None):
    """
    Most visited named places across all history (or a single year).
    Returns place name, city, visit count, and total dwell time.
    """
    con = _conn()
    year_clause = "AND substr(t.date,1,4) = ?" if year else ""
    params: tuple = (str(year),) if year else ()

    rows = con.execute(
        f"""
        SELECT
            t.geocode_name AS place,
            t.geocode_city AS city,
            t.geocode_country AS country,
            COUNT(DISTINCT t.date) AS days,
            COUNT(*) AS visits,
            SUM(
                CASE
                  WHEN t.segment_start IS NOT NULL AND t.segment_end IS NOT NULL
                  THEN (julianday(t.segment_end) - julianday(t.segment_start)) * 86400
                  ELSE 0
                END
            ) AS total_seconds
        FROM tracks t
        WHERE t.geocode_name IS NOT NULL AND t.geocode_name != '' AND COALESCE(t.passing,0) = 0
              {year_clause}
        GROUP BY t.geocode_name
        ORDER BY days DESC, visits DESC
        LIMIT ?
        """,
        params + (limit,),
    ).fetchall()
    con.close()

    result = []
    for r in rows:
        result.append({
            "place": r["place"],
            "city": r["city"],
            "country": _en(r["country"]),
            "days": r["days"],
            "visits": r["visits"],
            "total_hours": round((r["total_seconds"] or 0) / 3600, 1),
        })
    return result


@router.get("/city-timeline")
def get_city_timeline(year: int | None = None):
    """
    Chronological travel log: each city stay as {city, country, first_date, last_date, days}.
    Merges visits + tracks. Ordered by first_date descending.
    """
    con = _conn()
    year_clause = "AND substr(date, 1, 4) = ?" if year else ""
    params: tuple = (str(year),) if year else ()

    try:
        rows = con.execute(
            f"""
            SELECT city, country, date FROM (
                SELECT p.city, p.country, substr(v.date,1,10) AS date
                FROM   visits v JOIN places p ON p.id = v.place_id
                WHERE  p.city IS NOT NULL AND p.city != ''
                       {year_clause}
                UNION ALL
                SELECT t.geocode_city AS city, t.geocode_country AS country, substr(t.date,1,10) AS date
                FROM   tracks t
                WHERE  t.geocode_city IS NOT NULL AND t.geocode_city != ''
                       {year_clause}
            )
            GROUP BY city, country, date
            ORDER BY date
            """,
            params + params,
        ).fetchall()
    except Exception:
        con.close()
        return []

    catalan = _catalan()
    # Collapse consecutive days in same city into stays
    stays: list[dict] = []
    for r in rows:
        city, country, date = r["city"], _en(r["country"]), r["date"]
        if stays and stays[-1]["city"] == city and stays[-1]["country"] == country:
            stays[-1]["last_date"] = date
            stays[-1]["days"] += 1
        else:
            stays.append({"city": city, "country": country, "first_date": date, "last_date": date, "days": 1,
                          "region": region_for(country, [city], catalan)})

    con.close()
    return list(reversed(stays))


def _home_by_label(label: str):
    """(lat, lng, radius_m) for a home_places label, or None."""
    con = _daybook_conn()
    try:
        row = con.execute(
            "SELECT lat, lng, radius_m FROM home_places WHERE label = ?", (label,)
        ).fetchone()
    except sqlite3.OperationalError:
        return None
    finally:
        con.close()
    return (row["lat"], row["lng"], row["radius_m"] or 70) if row else None


def _home_track_dates(lat: float, lng: float, radius_m: int) -> list[dict]:
    """Every distinct date with a track point inside a home's radius, plus
    that home's city/country from the nearest matched point. A "Casa …" label
    isn't a real geocode_name, so it can't be looked up by string — this
    scans track points spatially instead. bbox pre-filter keeps it to one
    quick pass over `tracks`."""
    import math
    dlat = radius_m / 111_000.0
    dlng = radius_m / (111_000.0 * max(math.cos(math.radians(lat)), 0.01))
    con = _conn()
    try:
        rows = con.execute(
            """SELECT substr(date,1,10) AS date,
                      json_extract(points_json,'$[0].lat') AS la,
                      json_extract(points_json,'$[0].lng') AS ln,
                      geocode_city AS city, geocode_country AS country
               FROM tracks
               WHERE json_extract(points_json,'$[0].lat') BETWEEN ? AND ?
                 AND json_extract(points_json,'$[0].lng') BETWEEN ? AND ?""",
            (lat - dlat, lat + dlat, lng - dlng, lng + dlng),
        ).fetchall()
    finally:
        con.close()

    def hav_m(a, b, c, d):
        R = 6_371_000
        p1, p2 = math.radians(a), math.radians(c)
        dp, dl = math.radians(c - a), math.radians(d - b)
        h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
        return R * 2 * math.atan2(math.sqrt(h), math.sqrt(1 - h))

    seen: dict[str, dict] = {}
    for r in rows:
        if r["la"] is None or hav_m(lat, lng, r["la"], r["ln"]) > radius_m:
            continue
        seen.setdefault(r["date"], {"city": r["city"], "country": r["country"]})
    return [{"date": d, **v} for d, v in sorted(seen.items(), reverse=True)]


@router.get("/place-summary")
def get_place_summary(place: str, country: str | None = None):
    """One place's headline: total days, first/last visit, coordinates.

    `place` matches either a specific venue (tracks.geocode_name) or a whole
    city (tracks.geocode_city) — so a city-level link (e.g. from the Explore
    "Cities"/"Travel log" lists) lands on an aggregate of every visit in that
    city, not just visits to one exact geocoded venue. `country` disambiguates
    same-named cities in different countries. A "Casa …" home label resolves
    spatially (it's not a real geocode_name).
    """
    home = _home_by_label(place)
    if home:
        hlat, hlng, hrad = home
        rows = _home_track_dates(hlat, hlng, hrad)
        cities = [r["city"] for r in rows if r["city"]]
        countries = [r["country"] for r in rows if r["country"]]
        return {
            "place": place,
            "total_days": len(rows),
            "first_visit": rows[-1]["date"] if rows else None,
            "last_visit": rows[0]["date"] if rows else None,
            "city": _norm_city(max(set(cities), key=cities.count)) if cities else None,
            "country": _en(max(set(countries), key=countries.count)) if countries else None,
            "lat": hlat,
            "lng": hlng,
        }

    con = _conn()
    country_clause = "AND geocode_country = :country" if country else ""
    params = {"place": place, "country": country}
    try:
        meta = con.execute(
            f"""SELECT COUNT(DISTINCT substr(date,1,10)) AS total_days,
                      MIN(substr(date,1,10)) AS first_visit,
                      MAX(substr(date,1,10)) AS last_visit,
                      MAX(geocode_city) AS city,
                      MAX(geocode_country) AS country
               FROM tracks
               WHERE ((geocode_name = :place AND COALESCE(passing,0)=0) OR geocode_city = :place) {country_clause}""",
            params,
        ).fetchone()
        coords = con.execute(
            "SELECT lat, lng FROM place_names WHERE name = ? AND lat IS NOT NULL LIMIT 1",
            (place,),
        ).fetchone()
        if coords is None:
            # Fall back to the first point of a track segment at this place/city
            coords = con.execute(
                f"""SELECT json_extract(points_json, '$[0].lat') AS lat,
                          json_extract(points_json, '$[0].lng') AS lng
                   FROM tracks
                   WHERE ((geocode_name = :place AND COALESCE(passing,0)=0) OR geocode_city = :place) {country_clause}
                     AND points_json IS NOT NULL LIMIT 1""",
                params,
            ).fetchone()
    finally:
        con.close()
    return {
        "place": place,
        "total_days": meta["total_days"] if meta else 0,
        "first_visit": meta["first_visit"] if meta else None,
        "last_visit": meta["last_visit"] if meta else None,
        "city": _norm_city(meta["city"]) if meta and meta["city"] else None,
        "country": _en(meta["country"]) if meta and meta["country"] else None,
        "lat": coords["lat"] if coords else None,
        "lng": coords["lng"] if coords else None,
    }


@router.get("/place-dates")
def get_place_dates(
    place: str,
    year: int | None = None,
    limit: int = 100,
    offset: int = 0,
    country: str | None = None,
):
    """
    Dates a named place — or, if `place` matches a city rather than one exact
    venue, a whole city — was visited (newest first, paginated), with
    mood/energy from that day. `country` disambiguates same-named cities.
    A "Casa …" home label resolves spatially.
    """
    con = _conn()
    home = _home_by_label(place)
    if home:
        matched = _home_track_dates(home[0], home[1], home[2])
        if year:
            matched = [r for r in matched if r["date"][:4] == str(year)]
        rows = matched[offset:offset + limit]
    else:
        year_clause = "AND substr(t.date,1,4) = ?" if year else ""
        country_clause = "AND t.geocode_country = ?" if country else ""
        params: tuple = (str(year),) if year else ()
        params += (country,) if country else ()
        try:
            rows = con.execute(
                f"""
                SELECT DISTINCT substr(t.date,1,10) AS date,
                       t.geocode_city AS city,
                       t.geocode_country AS country
                FROM   tracks t
                WHERE  ((t.geocode_name = ? AND COALESCE(t.passing,0)=0) OR t.geocode_city = ?)
                       {year_clause} {country_clause}
                ORDER BY date DESC
                LIMIT ? OFFSET ?
                """,
                (place, place) + params + (limit, offset),
            ).fetchall()
        except Exception:
            con.close()
            return []

    if not rows:
        con.close()
        return []

    dates = [r["date"] for r in rows]
    placeholders = ",".join("?" * len(dates))
    try:
        day_rows = con.execute(
            f"SELECT date, mood, energy, mood_note FROM days WHERE date IN ({placeholders})",
            dates,
        ).fetchall()
    except Exception:
        day_rows = []

    day_map = {r["date"]: dict(r) for r in day_rows}
    con.close()

    result = []
    for r in rows:
        d = r["date"]
        day = day_map.get(d, {})
        result.append({
            "date": d,
            "city": r["city"],
            "country": _en(r["country"]),
            "mood": day.get("mood"),
            "energy": day.get("energy"),
            "mood_note": day.get("mood_note"),
        })
    return result


@router.get("/country-visits")
def get_country_visits(country: str, year: int | None = None):
    """
    Every stay in one country (English name, as listed in the Explore rollup),
    newest first. A stay = consecutive days seen there (a single missing day is
    bridged, e.g. a no-GPS day mid-holiday). Each stay carries its dates (with
    mood), the cities seen, and the overlapping auto-detected trip if any — so
    the country page can link straight into days and trips.
    """
    from datetime import date as _date

    yv = "AND substr(v.date,1,4) = ?" if year else ""
    yt = "AND substr(t.date,1,4) = ?" if year else ""
    params: tuple = (str(year),) if year else ()

    con = _conn()
    try:
        rows = con.execute(
            f"""SELECT DISTINCT substr(v.date,1,10) AS date, p.country, p.city
                FROM visits v LEFT JOIN place_names p ON p.place_id = v.place_id
                WHERE p.country IS NOT NULL {yv}
                UNION
                SELECT DISTINCT substr(t.date,1,10) AS date, t.geocode_country, t.geocode_city
                FROM tracks t
                WHERE t.geocode_country IS NOT NULL {yt}""",
            params + params,
        ).fetchall()
    finally:
        con.close()

    # Same name normalisation as /heatmap so "España" rows count as "Spain".
    cities_by_date: dict[str, set] = {}
    for r in rows:
        if (_en(r["country"]) or r["country"]) != country:
            continue
        cs = cities_by_date.setdefault(r["date"], set())
        if r["city"]:
            cs.add(_norm_city(r["city"]))

    dates = sorted(cities_by_date)
    if not dates:
        return {"country": country, "total_days": 0, "first_visit": None,
                "last_visit": None, "stays": []}

    # Mood/energy + trips live in daybook.db
    dcon = _daybook_conn()
    try:
        day_map: dict[str, dict] = {}
        for i in range(0, len(dates), 500):
            chunk = dates[i:i + 500]
            for r in dcon.execute(
                f"SELECT date, mood, energy FROM days WHERE date IN ({','.join('?' * len(chunk))})",
                chunk,
            ):
                day_map[r["date"]] = {"mood": r["mood"], "energy": r["energy"]}
        trips: list[dict] = []
        if dcon.execute("SELECT name FROM sqlite_master WHERE name='trips'").fetchone():
            has_hidden = any(r["name"] == "hidden" for r in dcon.execute("PRAGMA table_info(trips)"))
            trips = [dict(r) for r in dcon.execute(
                "SELECT start_date, end_date, return_date, user_name, auto_name FROM trips"
                + (" WHERE hidden = 0" if has_hidden else "")
            )]
    finally:
        dcon.close()

    # Group into stays: next day within 2 calendar days stays in the same run.
    runs: list[list[str]] = []
    for d in dates:
        if runs and (_date.fromisoformat(d) - _date.fromisoformat(runs[-1][-1])).days <= 2:
            runs[-1].append(d)
        else:
            runs.append([d])

    stays = []
    for run in reversed(runs):
        start, end = run[0], run[-1]
        city_counts: dict[str, int] = {}
        for d in run:
            for c in cities_by_date[d]:
                city_counts[c] = city_counts.get(c, 0) + 1
        trip = next(
            (t for t in trips
             if t["start_date"] <= end and (t["return_date"] or t["end_date"]) >= start),
            None,
        )
        stays.append({
            "start": start,
            "end": end,
            "n_days": len(run),
            "cities": [c for c, _ in sorted(city_counts.items(), key=lambda x: -x[1])][:6],
            "days": [{"date": d, **day_map.get(d, {"mood": None, "energy": None})} for d in reversed(run)],
            "trip": {
                "start_date": trip["start_date"],
                "end_date": trip["end_date"],
                "name": trip["user_name"] or trip["auto_name"],
            } if trip else None,
        })

    return {
        "country": country,
        "total_days": len(dates),
        "first_visit": dates[0],
        "last_visit": dates[-1],
        "stays": stays,
    }


# ── Overland ingestion ────────────────────────────────────────────────────────

OVERLAND_SCHEMA = """
CREATE TABLE IF NOT EXISTS overland_locations (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    recorded_at TEXT    NOT NULL,
    date        TEXT    NOT NULL,
    lat         REAL    NOT NULL,
    lng         REAL    NOT NULL,
    altitude    REAL,
    speed       REAL,
    course      REAL,
    h_accuracy  REAL,
    v_accuracy  REAL,
    battery     REAL,
    wifi        TEXT,
    motion      TEXT,
    processed   INTEGER NOT NULL DEFAULT 0,
    raw_json    TEXT    NOT NULL,
    UNIQUE(recorded_at)
);
CREATE INDEX IF NOT EXISTS idx_overland_date      ON overland_locations(date);
CREATE INDEX IF NOT EXISTS idx_overland_ts        ON overland_locations(recorded_at);
CREATE INDEX IF NOT EXISTS idx_overland_processed ON overland_locations(processed);
"""


def _ensure_overland_schema(con: sqlite3.Connection) -> None:
    # Migrate existing table first, before running CREATE TABLE IF NOT EXISTS
    cols = {r[1] for r in con.execute("PRAGMA table_info(overland_locations)")}
    if cols and "processed" not in cols:
        con.execute(
            "ALTER TABLE overland_locations ADD COLUMN processed INTEGER NOT NULL DEFAULT 0"
        )
        con.commit()
    con.executescript(OVERLAND_SCHEMA)
    con.commit()


def _overland_token() -> str | None:
    import os
    return os.environ.get("OVERLAND_TOKEN") or None


@router.post("/manual-visit")
async def add_manual_visit(request: Request):
    """
    Save a manually pinned location for today or yesterday only.
    Body: {date, lat, lng, place_name?, city?, arrived_at?, departed_at?}
    """
    from datetime import date as _date, timedelta
    body = await request.json()
    date_str = body.get("date", "")
    lat = body.get("lat")
    lng = body.get("lng")

    today = _date.today().isoformat()
    yesterday = (_date.today() - timedelta(days=1)).isoformat()
    if date_str not in (today, yesterday):
        raise HTTPException(status_code=400, detail="Manual visits only allowed for today or yesterday")
    if lat is None or lng is None:
        raise HTTPException(status_code=400, detail="lat and lng required")

    place_name = body.get("place_name")
    city = body.get("city")
    country = body.get("country")

    # Reverse-geocode for whatever's missing: the map sends the name you typed but no city, and the
    # Timeline lists a day by its cities — a pin without one (named "Casa Mallorca") never showed.
    if not place_name or not city:
        try:
            import urllib.parse, urllib.request, json as _json
            params = urllib.parse.urlencode({
                "lat": lat, "lon": lng,
                "format": "jsonv2", "zoom": 18, "addressdetails": 1,
            })
            req = urllib.request.Request(
                f"https://nominatim.openstreetmap.org/reverse?{params}",
                headers={"User-Agent": "daybook-personal/1.0", "Accept-Language": "en"},
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                geo = _json.loads(resp.read().decode())
            addr = geo.get("address", {})
            place_name = place_name or (
                geo.get("name") or addr.get("amenity") or addr.get("building")
                or addr.get("road") or geo.get("display_name", "").split(",")[0]
            )
            city = city or (
                addr.get("city") or addr.get("town") or addr.get("village")
                or addr.get("municipality") or addr.get("county")
            )
            country = country or addr.get("country")
        except Exception:
            place_name = place_name or f"{lat:.4f}, {lng:.4f}"

    arrived_at = body.get("arrived_at") or f"{date_str}T12:00:00Z"
    departed_at = body.get("departed_at") or f"{date_str}T12:30:00Z"
    pts_json = f'[{{"lat":{lat},"lng":{lng}}}]'

    from domains.locations import manual_places
    con = _conn()
    manual_places.ensure_column(con)
    # manual = 1: counts as a fix for where you slept / trips (manual_places), never dropped as en-route
    con.execute(
        """INSERT OR IGNORE INTO tracks
             (date, segment_start, segment_end, points_json,
              geocode_name, geocode_city, geocode_country, manual)
           VALUES (?,?,?,?,?,?,?,1)""",
        (date_str, arrived_at, departed_at, pts_json, place_name, city, country),
    )
    con.commit()

    # Keep location_days in sync
    from domains.locations.overland_process import _upsert_location_day
    _upsert_location_day(con, date_str)

    con.close()

    return {
        "status": "ok",
        "date": date_str,
        "place_name": place_name,
        "city": city,
        "lat": lat,
        "lng": lng,
    }


@router.post("/ingest/overland")
async def ingest_overland(request: Request, background: BackgroundTasks):
    """
    Receives location batches from the Overland iOS app.
    Saves raw points; they become tracks in the nightly sync (overland_process).
    Returns {"result":"ok"} immediately so Overland doesn't retry.
    """
    expected = _overland_token()
    if expected:
        auth = request.headers.get("Authorization", "")
        token = auth.removeprefix("Bearer ").strip()
        if token != expected:
            raise HTTPException(status_code=401, detail="Invalid token")

    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON")

    locations = body.get("locations", [])
    if not locations:
        return {"result": "ok", "saved": 0}

    con = _conn()
    _ensure_overland_schema(con)

    saved = skipped = 0
    affected_dates: set[str] = set()

    for loc in locations:
        try:
            props = loc.get("properties", {})
            coords = loc.get("geometry", {}).get("coordinates", [])
            if len(coords) < 2:
                skipped += 1
                continue

            lng, lat = coords[0], coords[1]
            # Reject null-island (GPS not acquired) and implausible coords
            if lat == 0.0 and lng == 0.0:
                skipped += 1
                continue
            alt = coords[2] if len(coords) > 2 else None

            # Drop fixes taken in the air (high GPS altitude or impossible ground
            # speed). Overland keeps logging in flight; those en-route points
            # otherwise scatter bogus places across the flight path. This works
            # even before the flight is logged in the logbook.
            if is_airborne(alt, props.get("speed")):
                skipped += 1
                continue

            ts = props.get("timestamp", "")
            if not ts:
                skipped += 1
                continue

            dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
            recorded_at = dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            # Bucket by the LOCAL calendar date at these coordinates, not UTC —
            # otherwise points near local midnight during travel (e.g. a 5am
            # arrival in Osaka) land on the wrong day. See domains/locations/tz_lookup.py.
            date = local_date_for_point(ts, lat, lng)

            con.execute(
                """INSERT OR IGNORE INTO overland_locations
                     (recorded_at, date, lat, lng, altitude,
                      speed, course, h_accuracy, v_accuracy,
                      battery, wifi, motion, raw_json)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    recorded_at, date, lat, lng, alt,
                    props.get("speed"), props.get("course"),
                    props.get("horizontal_accuracy"), props.get("vertical_accuracy"),
                    props.get("battery_level"),
                    props.get("wifi"),
                    json.dumps(props.get("motion", [])),
                    json.dumps(loc),
                ),
            )
            saved += 1
            affected_dates.add(date)
        except Exception:
            skipped += 1

    con.commit()
    con.close()

    # Stored raw only. Turning points into tracks (segments, passing, geocoding, flight cleanup)
    # runs once a night (daily_sync → overland_process --before today): doing it on every batch
    # kept the Pi's one CPU busy all day. Until then the day map draws the raw points (raw_line).

    return {"result": "ok", "saved": saved, "skipped": skipped}


# ── Narrative layer: world coverage, fun facts, trips (Plan Phase B) ──────────

_DAYBOOK_DB = Path(__file__).parents[3] / "infrastructure" / "db" / "daybook.db"
_COUNTRIES_JSON = Path(__file__).parents[3] / "domains" / "locations" / "countries.json"


def _daybook_conn() -> sqlite3.Connection:
    con = sqlite3.connect(_DAYBOOK_DB)
    con.row_factory = sqlite3.Row
    return con


def _country_meta() -> dict[str, dict]:
    with open(_COUNTRIES_JSON) as f:
        data = json.load(f)
    data.pop("_comment", None)
    return data


def _days_by_country(con: sqlite3.Connection, year: int | None = None) -> dict[str, set[str]]:
    """English country name → set of dates seen there (tracks ∪ visits)."""
    yc = "AND substr(date,1,4) = ?" if year else ""
    yp: tuple = (str(year),) if year else ()
    out: dict[str, set[str]] = {}
    for r in con.execute(
        f"SELECT date, geocode_country AS c FROM tracks WHERE geocode_country IS NOT NULL {yc}",
        yp,
    ):
        out.setdefault(_en(r["c"]), set()).add(r["date"])
    for r in con.execute(
        f"""SELECT v.date, p.country AS c
           FROM visits v JOIN place_names p ON p.place_id = v.place_id
           WHERE p.country IS NOT NULL {yc.replace('date', 'v.date')}""",
        yp,
    ):
        out.setdefault(_en(r["c"]), set()).add(r["date"])
    return out


# These two endpoints aggregate full location history — expensive on the Pi.
# Results only change with daily syncs, so cache in-process for 6 hours.
_NARRATIVE_CACHE: dict[str, tuple[float, dict]] = {}
_NARRATIVE_TTL_S = 6 * 3600


def _cached(key: str):
    import time as _time
    hit = _NARRATIVE_CACHE.get(key)
    if hit and _time.monotonic() - hit[0] < _NARRATIVE_TTL_S:
        return hit[1]
    return None


def _store(key: str, data: dict) -> dict:
    import time as _time
    _NARRATIVE_CACHE[key] = (_time.monotonic(), data)
    return data


@router.get("/world-coverage")
def world_coverage(year: int | None = None):
    """Countries visited vs the world: %, continent grouping, per-country detail."""
    cache_key = f"world-coverage:{year}"
    if (cached := _cached(cache_key)) is not None:
        return cached
    con = _conn()
    days_by_country = _days_by_country(con, year)

    # Cities per country (from both geocode sources)
    yc_t = "AND substr(date,1,4) = ?" if year else ""
    yp: tuple = (str(year),) if year else ()
    cities: dict[str, set[str]] = {}
    for r in con.execute(
        f"""SELECT geocode_country AS c, geocode_city AS city FROM tracks
           WHERE geocode_country IS NOT NULL AND geocode_city IS NOT NULL {yc_t}
           UNION
           SELECT p.country AS c, p.city FROM visits v
           JOIN place_names p ON p.place_id = v.place_id
           WHERE p.country IS NOT NULL AND p.city IS NOT NULL {yc_t.replace('date', 'v.date')}""",
        yp + yp,
    ):
        cities.setdefault(_en(r["c"]), set()).add(_norm_city(r["city"]))

    # Representative coordinate per country (mean of named-place coords) for the
    # geographic coverage map — self-contained, from the user's own visits.
    _cc: dict[str, list] = {}
    for r in con.execute(
        "SELECT country AS c, lat, lng FROM place_names "
        "WHERE country IS NOT NULL AND lat IS NOT NULL AND lat != 0"
    ):
        a = _cc.setdefault(_en(r["c"]), [0.0, 0.0, 0])
        a[0] += r["lat"]; a[1] += r["lng"]; a[2] += 1
    coords = {c: (round(s[0] / s[2], 4), round(s[1] / s[2], 4)) for c, s in _cc.items() if s[2] > 0}
    con.close()

    meta = _country_meta()
    details = []
    continents: dict[str, list[str]] = {}
    for country, dates in sorted(days_by_country.items(), key=lambda kv: -len(kv[1])):
        m = meta.get(country, {})
        latlng = coords.get(country)
        details.append({
            "country": country,
            "iso2": m.get("iso2"),
            "continent": m.get("continent", "Unknown"),
            "first_visit": min(dates),
            "last_visit": max(dates),
            "total_days": len(dates),
            "cities_visited": len(cities.get(country, set())),
            "lat": latlng[0] if latlng else None,
            "lng": latlng[1] if latlng else None,
        })
        continents.setdefault(m.get("continent", "Unknown"), []).append(country)

    # Manually-added countries (visited before tracking existed) — all-time only.
    existing = set(days_by_country.keys())
    if year is None:
        for r in _manual_countries():
            name = r["country"]
            if name in existing:
                continue
            m = meta.get(name, {})
            details.append({
                "country": name,
                "iso2": r["iso2"] or m.get("iso2"),
                "continent": m.get("continent", "Unknown"),
                "first_visit": r["first_visit"] or "",
                "last_visit": r["first_visit"] or "",
                "total_days": 0,
                "cities_visited": 0,
                "lat": None,
                "lng": None,
                "manual": True,
            })
            continents.setdefault(m.get("continent", "Unknown"), []).append(name)
            existing.add(name)

    total = len(meta)
    visited = len(existing)
    all_by_continent: dict[str, int] = {}
    for m in meta.values():
        all_by_continent[m["continent"]] = all_by_continent.get(m["continent"], 0) + 1

    return _store(cache_key, {
        "countries_visited": visited,
        "countries_total": total,
        "pct_world": round(visited / total * 100, 1) if total else 0,
        "continents": {
            cont: {
                "visited": sorted(continents.get(cont, [])),
                "visited_count": len(continents.get(cont, [])),
                "total": cnt,
            }
            for cont, cnt in sorted(all_by_continent.items())
        },
        "country_details": details,
        "all_countries": {c: m for c, m in sorted(meta.items())},
    })


@router.get("/fun-facts")
def fun_facts(year: int | None = None):
    """Stat cards: cosmic-scale distances, compass extremes, personal records."""
    cache_key = f"fun-facts:{year}"
    if (cached := _cached(cache_key)) is not None:
        return cached

    from domains.locations.home_base import home_from_periods

    con = _conn()
    cards: list[dict] = []
    yc = "AND substr(date,1,4) = ?" if year else ""
    yp: tuple = (str(year),) if year else ()
    scope = str(year) if year else "lifetime"

    def card(label, value, unit, subtitle, icon):
        cards.append({"label": label, "value": value, "unit": unit,
                      "subtitle": subtitle, "icon": icon})

    # ── Cosmic scale ──────────────────────────────────────────────────────
    total_km = 0.0
    if con.execute("SELECT name FROM sqlite_master WHERE name='location_days'").fetchone():
        row = con.execute(
            f"SELECT SUM(distance_meters)/1000.0 AS km FROM location_days WHERE 1=1 {yc}", yp
        ).fetchone()
        total_km = row["km"] or 0.0
    if total_km > 0:
        card("Around the Earth", round(total_km / 40_075, 2), "laps",
             f"{total_km:,.0f} km tracked {scope}", "🌍")
        card("To the Moon", round(total_km / 384_400 * 100, 1), "% of the way",
             "one-way, 384,400 km", "🌙")
        card("Around the Sun", round(total_km / 149_597_870 * 1000, 3), "‰ of an AU",
             "1 AU = 149.6M km", "☀️")

    # ── Compass extremes (visits ∪ overland) ─────────────────────────────
    def _extreme(col: str, direction: str):
        v = con.execute(
            f"""SELECT v.date, v.lat, v.lng, COALESCE(p.name, p.city, p.country) AS label
                FROM visits v LEFT JOIN place_names p ON p.place_id = v.place_id
                WHERE v.lat IS NOT NULL AND v.lat != 0 {yc.replace('date', 'v.date')}
                ORDER BY v.{col} {direction} LIMIT 1""",
            yp,
        ).fetchone()
        o = con.execute(
            f"""SELECT date, lat, lng, NULL AS label FROM overland_locations
                WHERE lat IS NOT NULL {yc} ORDER BY {col} {direction} LIMIT 1""",
            yp,
        ).fetchone()
        cands = [r for r in (v, o) if r is not None]
        if not cands:
            return None
        rev = direction == "DESC"
        return max(cands, key=lambda r: r[col]) if rev else min(cands, key=lambda r: r[col])

    for label, col, direction, icon in [
        ("Northernmost", "lat", "DESC", "⬆️"), ("Southernmost", "lat", "ASC", "⬇️"),
        ("Easternmost", "lng", "DESC", "➡️"), ("Westernmost", "lng", "ASC", "⬅️"),
    ]:
        r = _extreme(col, direction)
        if r:
            place = r["label"] or f"{r['lat']:.3f}, {r['lng']:.3f}"
            card(label, place, "", f"{r['date']} · {r['lat']:.3f}, {r['lng']:.3f}", icon)

    # Highest point: phone GPS ∪ Garmin activity altitude streams (the phone
    # rarely tracks in flight, so activities usually own this record).
    best_alt: tuple[float, str, str] | None = None  # (alt, date, source)
    alt = con.execute(
        f"""SELECT date, MAX(altitude) AS alt FROM overland_locations
           WHERE altitude IS NOT NULL AND altitude < 15000 {yc}""",
        yp,
    ).fetchone()
    if alt and alt["alt"]:
        best_alt = (alt["alt"], alt["date"], "phone GPS")
    try:
        dcon0 = _daybook_conn()
        stream_rows = dcon0.execute(
            f"""SELECT a.date, s.data_json
                FROM activity_streams s JOIN activities a ON a.id = s.activity_id
                WHERE s.stream_type IN ('altitude', 'elevation')
                  {yc.replace('date', 'a.date')}""",
            yp,
        ).fetchall()
        for r in stream_rows:
            try:
                values = [v for v in json.loads(r["data_json"]) if isinstance(v, (int, float))]
            except (ValueError, TypeError):
                continue
            if values:
                m = max(values)
                if m < 15000 and (best_alt is None or m > best_alt[0]):
                    best_alt = (m, r["date"], "activity")
        dcon0.close()
    except sqlite3.OperationalError:
        pass
    if best_alt:
        card("Highest point", round(best_alt[0]), "m",
             f"{best_alt[2]} · {best_alt[1]}", "⛰️")

    # ── Farthest from home (per-day centroid vs the home active that day) ─
    # Everything resolves in memory — no per-date SQL (this loop once took
    # ~17 s via repeated fallback queries and hung the /explore page).
    day_rows = con.execute(
        f"""SELECT date, AVG(lat) AS lat, AVG(lng) AS lng FROM visits
           WHERE lat IS NOT NULL {yc} GROUP BY date ORDER BY date""",
        yp,
    ).fetchall()
    import math as _math
    import statistics as _stats
    from collections import deque as _deque

    def _hav(lat1, lng1, lat2, lng2):
        p1, p2 = _math.radians(lat1), _math.radians(lat2)
        dp, dl = _math.radians(lat2 - lat1), _math.radians(lng2 - lng1)
        a = _math.sin(dp / 2) ** 2 + _math.cos(p1) * _math.cos(p2) * _math.sin(dl / 2) ** 2
        return 2 * 6371 * _math.asin(_math.sqrt(a))

    farthest = None
    rolling: _deque = _deque(maxlen=30)  # fallback home: last 30 day-centroids
    for r in day_rows:
        h = home_from_periods(r["date"])
        if h is None and len(rolling) >= 5:
            h = {"label": "GPS centroid",
                 "lat": _stats.median(p[0] for p in rolling),
                 "lng": _stats.median(p[1] for p in rolling)}
        if h is not None:
            d = _hav(h["lat"], h["lng"], r["lat"], r["lng"])
            if farthest is None or d > farthest[0]:
                farthest = (d, r["date"], h["label"])
        rolling.append((r["lat"], r["lng"]))
    if farthest:
        card("Farthest from home", round(farthest[0]), "km",
             f"{farthest[1]} · home was {farthest[2]}", "🛰️")

    # ── Personal scale ────────────────────────────────────────────────────
    dcon = _daybook_conn()
    run = dcon.execute(
        f"""SELECT SUM(distance_meters)/1000.0 AS km FROM activities
           WHERE LOWER(COALESCE(activity_type,'')) LIKE '%run%' {yc}""",
        yp,
    ).fetchone()
    dcon.close()
    if run and run["km"]:
        card("Marathons run", round(run["km"] / 42.195, 1), "equivalents",
             f"{run['km']:,.0f} km on foot · {scope}", "🏃")

    if con.execute("SELECT name FROM sqlite_master WHERE name='location_days'").fetchone():
        top_day = con.execute(
            f"SELECT date, distance_meters/1000.0 AS km FROM location_days WHERE 1=1 {yc} ORDER BY distance_meters DESC LIMIT 1",
            yp,
        ).fetchone()
        if top_day:
            card("Longest day", round(top_day["km"]), "km", top_day["date"], "🚀")
        top_month = con.execute(
            f"""SELECT substr(date,1,7) AS m, SUM(distance_meters)/1000.0 AS km
               FROM location_days WHERE 1=1 {yc} GROUP BY m ORDER BY km DESC LIMIT 1""",
            yp,
        ).fetchone()
        if top_month:
            card("Biggest month", round(top_month["km"]), "km", top_month["m"], "📅")

    # ── Country diversity (Shannon entropy over days per country) ────────
    days_by_country = _days_by_country(con, year)
    counts = [len(v) for v in days_by_country.values()]
    n = sum(counts)
    if n > 0 and len(counts) > 1:
        h_val = -sum((c / n) * _math.log(c / n) for c in counts)
        card("Country diversity", round(h_val, 2), "Shannon H",
             f"{len(counts)} countries · higher = more diverse", "🧭")

    # Most consecutive days in a foreign country (vs modal = home country)
    if days_by_country:
        home_country = max(days_by_country.items(), key=lambda kv: len(kv[1]))[0]
        foreign_dates = sorted(set().union(
            *[v for k, v in days_by_country.items() if k != home_country]
        ) - days_by_country.get(home_country, set()))
        best = streak = 0
        prev = None
        from datetime import date as _date, timedelta as _td
        for ds in foreign_dates:
            d = _date.fromisoformat(ds)
            streak = streak + 1 if prev is not None and d - prev == _td(days=1) else 1
            best = max(best, streak)
            prev = d
        if best >= 2:
            card("Longest stretch abroad", best, "days",
                 f"consecutive days outside {home_country}", "🧳")

    con.close()
    return _store(cache_key, {"cards": cards})


@router.get("/trips")
def list_trips(limit: int = 100, offset: int = 0, year: int | None = None):
    """Auto-detected trips (nights away from home), newest first."""
    con = _daybook_conn()
    if not con.execute("SELECT name FROM sqlite_master WHERE name='trips'").fetchone():
        con.close()
        return {"trips": [], "total": 0}
    # `hidden` may not exist on older DBs — tolerate its absence.
    has_hidden = any(
        r["name"] == "hidden" for r in con.execute("PRAGMA table_info(trips)")
    )
    hide = "hidden = 0" if has_hidden else "1=1"
    if year:
        yc = f"WHERE {hide} AND (substr(start_date,1,4) = ? OR substr(end_date,1,4) = ?)"
        yp: tuple = (str(year), str(year))
    else:
        yc = f"WHERE {hide}"
        yp = ()
    total = con.execute(f"SELECT COUNT(*) AS n FROM trips {yc}", yp).fetchone()["n"]
    rows = con.execute(
        f"""SELECT * FROM trips {yc} ORDER BY start_date DESC LIMIT ? OFFSET ?""",
        yp + (limit, offset),
    ).fetchall()
    trips = [_trip_row_to_dict(r, con) for r in rows]
    con.close()
    return {"trips": trips, "total": total}


def _catalan() -> set[str]:
    """Catalan city names, raw and as _norm_city spells them (cached in domains.locations.regions)."""
    loc = _conn()
    try:
        raw = catalan_cities(loc)
    finally:
        loc.close()
    return raw | {_norm_city(c) or c for c in raw}


def _trip_row_to_dict(r: sqlite3.Row, con: sqlite3.Connection) -> dict:
    t = dict(r)
    t["countries"] = [_en(c) for c in json.loads(t.pop("countries_json") or "[]")]
    t["cities"] = json.loads(t.pop("cities_json") or "[]")
    t["name"] = t["user_name"] or t["auto_name"]
    t["primary_country"] = _en(t["primary_country"])
    n_nights = 1 + (
        datetime.fromisoformat(t["end_date"]) - datetime.fromisoformat(t["start_date"])
    ).days
    # split from the trip before it (trip_splits) → it can be joined back
    try:
        t["split_from_previous"] = con.execute("SELECT 1 FROM trip_splits WHERE split_date=?",
                                               (t["start_date"],)).fetchone() is not None
    except sqlite3.OperationalError:
        t["split_from_previous"] = False
    t["n_days"] = n_nights          # kept for backward compatibility
    t["n_nights"] = n_nights        # nights away from home
    # Passenger flights (not the pilot roster) within the trip window, including
    # the home-coming/travel-back day when known.
    range_end = t.get("return_date") or t["end_date"]
    t["passenger_flight_count"] = con.execute(
        "SELECT COUNT(*) FROM passenger_flights WHERE date BETWEEN ? AND ?",
        (t["start_date"], range_end),
    ).fetchone()[0]
    # The travel journal (domains/travel): moments logged in the window, and its cover.
    t["moment_count"] = 0
    if con.execute("SELECT 1 FROM sqlite_master WHERE name='moments'").fetchone():
        t["moment_count"] = con.execute(
            "SELECT COUNT(*) FROM moments WHERE date BETWEEN ? AND ?", (t["start_date"], range_end),
        ).fetchone()[0]
        from domains.travel.journal import story_row
        srow = story_row(con, t["start_date"], range_end) or {}
        cover = None
        if srow.get("cover_photo_id"):
            cover = con.execute("SELECT thumb_path, path FROM moment_photos WHERE id=?",
                                (srow["cover_photo_id"],)).fetchone()
        if cover is None and t["moment_count"]:
            cover = con.execute(
                """SELECT p.thumb_path, p.path FROM moment_photos p JOIN moments m ON m.id = p.moment_id
                   WHERE m.date BETWEEN ? AND ? ORDER BY m.date, m.taken_at, p.sort LIMIT 1""",
                (t["start_date"], range_end)).fetchone()
        if cover is not None:
            t["cover_photo_path"] = cover[0] or cover[1]
    return t


@router.get("/trips/{start_date}/{end_date}")
def get_trip(start_date: str, end_date: str):
    """A single trip by its start/end dates."""
    con = _daybook_conn()
    if not con.execute("SELECT name FROM sqlite_master WHERE name='trips'").fetchone():
        con.close()
        raise HTTPException(404, "No trips table")
    row = con.execute(
        "SELECT * FROM trips WHERE start_date = ? AND end_date = ?",
        (start_date, end_date),
    ).fetchone()
    if row is None:
        con.close()
        raise HTTPException(404, "Trip not found")
    result = _trip_row_to_dict(row, con)
    con.close()
    return result


class TripRename(BaseModel):
    user_name: str | None = None


@router.patch("/trips/{start_date}/{end_date}")
def rename_trip(start_date: str, end_date: str, body: TripRename):
    """Set a custom name for a trip (keyed by its start/end dates). Empty clears
    it back to the auto-generated name."""
    con = _daybook_conn()
    if not con.execute("SELECT name FROM sqlite_master WHERE name='trips'").fetchone():
        con.close()
        raise HTTPException(404, "No trips table")
    name = (body.user_name or "").strip() or None
    cur = con.execute(
        "UPDATE trips SET user_name = ? WHERE start_date = ? AND end_date = ?",
        (name, start_date, end_date),
    )
    con.commit()
    updated = cur.rowcount
    con.close()
    if not updated:
        raise HTTPException(404, "Trip not found")
    return {"status": "ok", "name": name}


class TripSplit(BaseModel):
    on: str                                # the first night of the new (second) trip
    first_name: str | None = None
    second_name: str | None = None


@router.post("/trips/{start_date}/{end_date}/split")
def split_trip(start_date: str, end_date: str, body: TripSplit):
    """One detected trip → two (Tenerife → Barcelona → somewhere else without a night at home).
    Kept as a rule (trip_splits), so the nightly rebuild splits it the same way."""
    from domains.locations.trip_detection import split_trip as _split
    try:
        return {"trips": _split(start_date, end_date, body.on, (body.first_name, body.second_name))}
    except LookupError as e:
        raise HTTPException(404, str(e))
    except ValueError as e:
        raise HTTPException(422, str(e))


@router.post("/trips/{start_date}/{end_date}/join")
def join_trip(start_date: str, end_date: str):
    """Undo a split: this trip joins the one before it again."""
    from domains.locations.trip_detection import join_trip as _join
    try:
        return {"trips": _join(start_date, end_date)}
    except ValueError as e:
        raise HTTPException(422, str(e))


@router.get("/trips/{start_date}/{end_date}/nights")
def trip_nights(start_date: str, end_date: str):
    """Each night of the trip with where you were — to pick where to split it."""
    from datetime import date as _date, timedelta as _td
    from domains.locations.trip_detection import _day_context
    lcon = _conn()
    try:
        ctx = _day_context(lcon, start_date, end_date)
    except sqlite3.OperationalError:
        ctx = {}
    finally:
        lcon.close()
    out, d = [], _date.fromisoformat(start_date)
    while d <= _date.fromisoformat(end_date):
        c = ctx.get(d.isoformat()) or {}
        city = c["cities"].most_common(1)[0][0] if c.get("cities") else None
        country = c["countries"].most_common(1)[0][0] if c.get("countries") else None
        out.append({"date": d.isoformat(), "city": city, "country": _en(country) if country else None})
        d += _td(days=1)
    return {"nights": out}


@router.delete("/trips/{start_date}/{end_date}")
def delete_trip(start_date: str, end_date: str):
    """Dismiss a trip. Soft-delete via `hidden` so the nightly detector (which
    upserts by start/end and never touches `hidden`) can't resurrect it. The
    underlying days are untouched."""
    con = _daybook_conn()
    if not con.execute("SELECT name FROM sqlite_master WHERE name='trips'").fetchone():
        con.close()
        raise HTTPException(404, "No trips table")
    has_hidden = any(
        r["name"] == "hidden" for r in con.execute("PRAGMA table_info(trips)")
    )
    if has_hidden:
        cur = con.execute(
            "UPDATE trips SET hidden = 1 WHERE start_date = ? AND end_date = ?",
            (start_date, end_date),
        )
    else:
        cur = con.execute(
            "DELETE FROM trips WHERE start_date = ? AND end_date = ?",
            (start_date, end_date),
        )
    con.commit()
    updated = cur.rowcount
    con.close()
    if not updated:
        raise HTTPException(404, "Trip not found")
    return {"status": "ok"}


# ── Manual country visits (visited before tracking existed) ───────────────────

_MANUAL_DDL = """CREATE TABLE IF NOT EXISTS manual_country_visits (
    iso2 TEXT PRIMARY KEY,
    country TEXT NOT NULL,
    first_visit TEXT,
    note TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
)"""


def _manual_countries() -> list[sqlite3.Row]:
    con = _daybook_conn()
    if not con.execute("SELECT name FROM sqlite_master WHERE name='manual_country_visits'").fetchone():
        con.close()
        return []
    rows = con.execute("SELECT iso2, country, first_visit, note FROM manual_country_visits ORDER BY country").fetchall()
    con.close()
    return rows


class ManualCountryIn(BaseModel):
    iso2: str | None = None
    country: str | None = None
    first_visit: str | None = None
    note: str | None = None


@router.get("/manual-countries")
def get_manual_countries():
    return [dict(r) for r in _manual_countries()]


@router.post("/manual-countries")
def add_manual_country(body: ManualCountryIn):
    """Mark a country visited by hand. Resolves the ISO2 ↔ English-name pair from
    countries.json so it dedupes cleanly against tracked visits."""
    meta = _country_meta()
    country = body.country
    iso2 = (body.iso2 or "").upper() or None
    if country and country in meta and not iso2:
        iso2 = meta[country]["iso2"]
    if iso2 and not country:
        for name, m in meta.items():
            if m.get("iso2") == iso2:
                country = name
                break
    if not iso2 or not country:
        raise HTTPException(422, "Provide a known country or iso2")
    con = _daybook_conn()
    con.execute(_MANUAL_DDL)
    con.execute(
        "INSERT OR REPLACE INTO manual_country_visits (iso2, country, first_visit, note) VALUES (?,?,?,?)",
        (iso2, country, (body.first_visit or None), (body.note or None)),
    )
    con.commit()
    con.close()
    _NARRATIVE_CACHE.clear()  # coverage is cached 6h — refresh it now
    return {"status": "ok", "iso2": iso2, "country": country}


@router.delete("/manual-countries/{iso2}")
def delete_manual_country(iso2: str):
    con = _daybook_conn()
    if con.execute("SELECT name FROM sqlite_master WHERE name='manual_country_visits'").fetchone():
        con.execute("DELETE FROM manual_country_visits WHERE iso2 = ?", (iso2.upper(),))
        con.commit()
    con.close()
    _NARRATIVE_CACHE.clear()
    return {"status": "ok"}
