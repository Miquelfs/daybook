"""
Bikes — which bike each ride was on, what each bike is, and how they compare.

A ride's bike is your pick (`activity_bikes`, bike_id NULL = "no bike of mine") or, failing that,
the bike whose *usage window* (`used_from` … `used_to`) covers the ride's day — the narrowest
window wins, so a rental for a trip beats the everyday bike, and a new bike from its first day beats
the old one. A bike with no dates at all takes the days no dated bike covers. Indoor / virtual rides get no bike unless you pick one (the trainer's speed says nothing
about a bike). Computed on every read: add a bike with a start date and past rides follow.

First run seeds the history: Megamo Jakar 30 until 21 Aug 2025, Pinarello Razha from 22 Aug 2025,
Taiwan Rental over the Taiwan tour block (or the Taiwan trip).

Where a ride was: the trip it falls in (its first city), else your `location` life period that day.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import date

KIT_KG = 1.5          # bottles, tools, saddle bag — on top of the bike's own weight for estimated power
SEEDED_KEY = "bikes_seeded"

RIDE_SQL = ("(a.activity_type LIKE '%cycl%' OR a.activity_type LIKE '%bik%' OR a.activity_type LIKE '%ride%' "
            "OR a.activity_type LIKE '%gravel%')")
INDOOR = ("indoor", "virtual", "trainer")
DEDUP = """AND NOT (a.source='strava' AND EXISTS (SELECT 1 FROM activities g WHERE g.date = a.date
           AND g.source='garmin' AND g.strava_id = CAST(SUBSTR(a.id, 8) AS TEXT)))"""

FIELDS = ("name", "kind", "brand", "model", "year", "weight_kg", "frame_size", "groupset", "tyres", "color",
          "used_from", "used_to", "notes", "retired")
KINDS = ("road", "gravel", "mtb", "tt", "city", "rental", "other")


def ensure(conn: sqlite3.Connection) -> None:
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS bikes (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            name        TEXT NOT NULL,
            kind        TEXT NOT NULL DEFAULT 'road',     -- road | gravel | mtb | tt | city | rental | other
            brand       TEXT,
            model       TEXT,
            year        INTEGER,
            weight_kg   REAL,                             -- the bike alone; estimated power adds KIT_KG
            frame_size  TEXT,
            groupset    TEXT,
            tyres       TEXT,
            color       TEXT,                             -- hex, for charts
            used_from   TEXT,                             -- rides from this day are on it (unless picked)…
            used_to     TEXT,                             -- …up to this day (NULL = still)
            notes       TEXT,
            retired     INTEGER NOT NULL DEFAULT 0,
            created_at  TEXT DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
        );
        CREATE TABLE IF NOT EXISTS activity_bikes (
            activity_id TEXT PRIMARY KEY,
            bike_id     INTEGER,                          -- NULL = not one of my bikes
            updated_at  TEXT DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
        );
    """)
    conn.commit()


def _taiwan_window(conn) -> tuple[str, str] | None:
    for sql in ("SELECT start_date, end_date FROM training_blocks WHERE lower(name) LIKE '%taiwan%' ORDER BY start_date DESC LIMIT 1",
                "SELECT start_date, end_date FROM trips WHERE countries_json LIKE '%Taiwan%' OR primary_country LIKE '%Taiwan%' "
                "ORDER BY start_date DESC LIMIT 1"):
        try:
            r = conn.execute(sql).fetchone()
        except sqlite3.OperationalError:
            continue
        if r and r[0]:
            return r[0], r[1]
    return None


def seed(conn) -> None:
    """Once: the three bikes of the history so far (never again — a deleted bike stays deleted)."""
    ensure(conn)
    if conn.execute("SELECT 1 FROM app_settings WHERE key = ?", (SEEDED_KEY,)).fetchone():
        return
    if not conn.execute("SELECT 1 FROM bikes").fetchone():
        tw = _taiwan_window(conn)
        rows = [
            ("Megamo Jakar 30", "gravel", "Megamo", "Jakar 30", None, "2025-08-21", "#2F5A3C", 0),
            ("Pinarello Razha", "road", "Pinarello", "Razha", "2025-08-22", None, "#C2410C", 0),
            ("Taiwan Rental", "rental", None, None, tw[0] if tw else None, tw[1] if tw else None, "#0369A1", 1),
        ]
        conn.executemany("INSERT INTO bikes (name, kind, brand, model, used_from, used_to, color, retired) VALUES (?,?,?,?,?,?,?,?)", rows)
    conn.execute("INSERT OR REPLACE INTO app_settings (key, value) VALUES (?, '1')", (SEEDED_KEY,))
    conn.commit()


# ── which bike ───────────────────────────────────────────────────────────────

def _bikes(conn) -> list[dict]:
    return [dict(r) for r in conn.execute("SELECT * FROM bikes ORDER BY COALESCE(used_from, '0000'), id")]


def _by_window(bikes: list[dict], d: str) -> int | None:
    fits = [b for b in bikes if (b["used_from"] or "0000-00-00") <= d <= (b["used_to"] or "9999-12-31")
            and (b["used_from"] or b["used_to"])]
    if not fits:
        # A bike with no dates is the fallback: it takes the days no dated bike covers (the oldest such bike,
        # never a retired one) — clearing a bike's dates must not leave its rides with no bike.
        loose = [b for b in bikes if not b["used_from"] and not b["used_to"] and not b["retired"]]
        return min(loose, key=lambda b: b["id"])["id"] if loose else None
    span = lambda b: (date.fromisoformat(b["used_to"] or "9999-12-31") - date.fromisoformat(b["used_from"] or "1900-01-01")).days
    return min(fits, key=span)["id"]


def is_indoor(activity_type: str | None) -> bool:
    t = (activity_type or "").lower()
    return any(k in t for k in INDOOR)


def rides(conn, since: str | None = None, until: str | None = None) -> list[dict]:
    """Every ride with its bike: {…activity, bike_id, picked}. bike_id None = no bike (indoor, or not mine)."""
    bikes = _bikes(conn)
    picks = {r[0]: r[1] for r in conn.execute("SELECT activity_id, bike_id FROM activity_bikes")}
    where, args = "", []
    if since:
        where += " AND a.date >= ?"; args.append(since)
    if until:
        where += " AND a.date <= ?"; args.append(until)
    out = []
    for r in conn.execute(f"""SELECT a.id, a.date, a.name, a.activity_type, a.distance_meters, a.elevation_gain_meters,
                                     COALESCE(a.moving_time_seconds, a.duration_seconds) AS secs, a.avg_heart_rate,
                                     a.avg_speed_mps, a.start_lat, a.start_lng
                              FROM activities a WHERE {RIDE_SQL} {DEDUP} {where} ORDER BY a.date""", args):
        r = dict(r)
        if r["id"] in picks:
            r["bike_id"], r["picked"] = picks[r["id"]], True
        else:
            r["bike_id"] = None if is_indoor(r["activity_type"]) else _by_window(bikes, r["date"])
            r["picked"] = False
        out.append(r)
    return out


def bike_of(conn, activity_id: str) -> dict | None:
    """{bike, picked} for one activity, or None when it isn't a ride."""
    a = conn.execute(f"SELECT a.id, a.date, a.activity_type FROM activities a WHERE a.id = ? AND {RIDE_SQL}", (activity_id,)).fetchone()
    if not a:
        return None
    pick = conn.execute("SELECT bike_id FROM activity_bikes WHERE activity_id = ?", (activity_id,)).fetchone()
    if pick:
        bid, picked = pick[0], True
    else:
        bid, picked = (None if is_indoor(a["activity_type"]) else _by_window(_bikes(conn), a["date"])), False
    b = conn.execute("SELECT * FROM bikes WHERE id = ?", (bid,)).fetchone() if bid else None
    return {"bike": dict(b) if b else None, "picked": picked}


def pick(conn, activity_ids: list[str], bike_id: int | None, auto: bool = False) -> None:
    """Set the bike of these rides; `auto` drops the pick (back to the usage windows); bike_id None = not mine."""
    for aid in activity_ids:
        if auto:
            conn.execute("DELETE FROM activity_bikes WHERE activity_id = ?", (aid,))
        else:
            conn.execute("""INSERT INTO activity_bikes (activity_id, bike_id) VALUES (?, ?)
                            ON CONFLICT(activity_id) DO UPDATE SET bike_id = excluded.bike_id,
                            updated_at = strftime('%Y-%m-%dT%H:%M:%SZ','now')""", (aid, bike_id))
    conn.commit()


def weight_for(conn, activity_id: str) -> float | None:
    """Bike + kit for estimated power, when the ride's bike has a weight."""
    try:
        b = bike_of(conn, activity_id)
    except sqlite3.OperationalError:
        return None
    w = b and b["bike"] and b["bike"]["weight_kg"]
    return round(w + KIT_KG, 1) if w else None


# ── where ────────────────────────────────────────────────────────────────────

def _where(conn) -> callable:
    trips = []
    try:
        for t in conn.execute("SELECT start_date, end_date, cities_json, primary_country, COALESCE(user_name, auto_name) n FROM trips WHERE COALESCE(hidden,0)=0"):
            try:
                city = (json.loads(t["cities_json"] or "[]") or [None])[0]
            except ValueError:
                city = None
            trips.append((t["start_date"], t["end_date"], city or t["primary_country"] or t["n"]))
    except sqlite3.OperationalError:
        pass
    homes = []
    try:
        homes = [(p["start_date"], p["end_date"] or "9999-12-31", p["label"]) for p in
                 conn.execute("SELECT start_date, end_date, label FROM life_periods WHERE category = 'location' ORDER BY start_date")]
    except sqlite3.OperationalError:
        pass

    def where(d: str) -> str:
        for s, e, name in trips:
            if s <= d <= e:
                return name
        hit = [h for h in homes if h[0] <= d <= h[1]]
        return hit[-1][2] if hit else "Home"
    return where


# ── per bike ─────────────────────────────────────────────────────────────────

def _stats(rs: list[dict]) -> dict:
    out_r = [r for r in rs if not is_indoor(r["activity_type"])]
    km = sum((r["distance_meters"] or 0) for r in rs) / 1000
    secs = sum((r["secs"] or 0) for r in rs)
    climb = sum((r["elevation_gain_meters"] or 0) for r in rs)

    def speed(sel):
        d = sum((r["distance_meters"] or 0) for r in sel)
        t = sum((r["secs"] or 0) for r in sel)
        return round(d / t * 3.6, 1) if t > 0 and d > 0 else None

    def climb_rate(r):
        return (r["elevation_gain_meters"] or 0) / max((r["distance_meters"] or 1) / 1000, 0.1)

    longish = [r for r in out_r if (r["distance_meters"] or 0) >= 20000]
    flat = [r for r in longish if climb_rate(r) < 8]
    hilly = [r for r in longish if climb_rate(r) >= 15]
    hr = [r["avg_heart_rate"] for r in out_r if r["avg_heart_rate"]]
    return {
        "rides": len(rs), "km": round(km), "hours": round(secs / 3600, 1), "climb_m": round(climb),
        "speed": speed(out_r), "speed_flat": speed(flat), "speed_hilly": speed(hilly),
        "flat_rides": len(flat), "hilly_rides": len(hilly),
        "avg_hr": round(sum(hr) / len(hr)) if hr else None,
        "first": rs[0]["date"] if rs else None, "last": rs[-1]["date"] if rs else None,
    }


def overview(conn) -> dict:
    """Every bike with its numbers, plus the rides with no bike (indoor / not mine)."""
    bikes = _bikes(conn)
    rs = rides(conn)
    where = _where(conn)
    out = []
    for b in bikes:
        mine = [r for r in rs if r["bike_id"] == b["id"]]
        places: dict[str, float] = {}
        for r in mine:
            w = where(r["date"])
            places[w] = places.get(w, 0) + (r["distance_meters"] or 0) / 1000
        longest = max(mine, key=lambda r: r["distance_meters"] or 0) if mine else None
        months: dict[str, float] = {}
        for r in mine:
            months[r["date"][:7]] = months.get(r["date"][:7], 0) + (r["distance_meters"] or 0) / 1000
        out.append({
            **b, **_stats(mine),
            "places": [{"name": k, "km": round(v)} for k, v in sorted(places.items(), key=lambda x: -x[1])[:6]],
            "longest": {"id": longest["id"], "date": longest["date"], "name": longest["name"],
                        "km": round((longest["distance_meters"] or 0) / 1000, 1)} if longest else None,
            "months": [{"month": k, "km": round(v)} for k, v in sorted(months.items())],
            "picked": sum(1 for r in mine if r["picked"]),
        })
    none = [r for r in rs if r["bike_id"] is None]
    return {"bikes": out, "unassigned": {"rides": len(none), "indoor": sum(1 for r in none if is_indoor(r["activity_type"]))},
            "kit_kg": KIT_KG}


def ride_list(conn, bike_id: int | None, limit: int = 60) -> list[dict]:
    where = _where(conn)
    rs = [r for r in rides(conn) if r["bike_id"] == bike_id]
    return [{"id": r["id"], "date": r["date"], "name": r["name"], "type": r["activity_type"],
             "km": round((r["distance_meters"] or 0) / 1000, 1), "climb_m": round(r["elevation_gain_meters"] or 0),
             "speed": round((r["distance_meters"] or 0) / r["secs"] * 3.6, 1) if r["secs"] else None,
             "picked": r["picked"], "where": where(r["date"])} for r in reversed(rs[-limit:])]


def save(conn, data: dict, bike_id: int | None = None) -> dict:
    vals = {k: data[k] for k in FIELDS if k in data}
    if "kind" in vals and vals["kind"] not in KINDS:
        raise ValueError(f"kind must be one of {', '.join(KINDS)}")
    for k in ("used_from", "used_to"):
        if vals.get(k):
            date.fromisoformat(vals[k])
    if bike_id is None:
        if not (vals.get("name") or "").strip():
            raise ValueError("A bike needs a name")
        cols = list(vals)
        cur = conn.execute(f"INSERT INTO bikes ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})", [vals[c] for c in cols])
        bike_id = cur.lastrowid
    elif vals:
        conn.execute(f"UPDATE bikes SET {', '.join(f'{k} = ?' for k in vals)} WHERE id = ?", [*vals.values(), bike_id])
    conn.commit()
    r = conn.execute("SELECT * FROM bikes WHERE id = ?", (bike_id,)).fetchone()
    return dict(r) if r else {}


def delete(conn, bike_id: int) -> None:
    """The bike goes; rides picked onto it go back to the usage windows."""
    conn.execute("DELETE FROM activity_bikes WHERE bike_id = ?", (bike_id,))
    conn.execute("DELETE FROM bikes WHERE id = ?", (bike_id,))
    conn.commit()
