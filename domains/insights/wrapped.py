"""
Wrapped — a stretch of life told as a handful of story cards, from what Daybook already holds.

An *occasion* is just a window with a name:
  year:2026        the calendar year (so far, while it runs)
  birthday:34      age 34 — birthday to the day before the next one
  decade:2020      the 2020s
  age:30           your 30s
  event:<id>       the year after a life event ("A year since …")

`cards()` turns a window into cards — only the ones with something to say. Every number is computed
here (no AI): steps, sport, sleep, how the days felt, habits, people, travel, flying, books / places
to eat / songs, milestones, chess, and the best day. Comparisons are against the window of the same
length just before. A card names its day / trip / activity with a link, as everywhere in Daybook.

An event's Wrapped is about the event, not the year around it: the day itself (the activity, where,
who with, the weather, how it felt, its photo), plus — for a bike — the rides since (`life_events.wrapped`:
NULL = auto, hide, day, cycling, running; a loss is hidden by default). Hidden events never show in any
Wrapped. Tags only count from TAGS_SINCE (they weren't tracked properly before).

`pick_fresh()` is what Today offers: a year from 20 Dec to 14 Jan, a birthday year and an event's
anniversary for 14 days after the date.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import date, timedelta

MIN_DAYS = 30            # a window with less recorded than this isn't worth a Wrapped
FRESH_DAYS = 14
EVEREST_M = 8849
STEP_M = 0.75

DEDUP = """AND NOT (source='strava' AND EXISTS (SELECT 1 FROM activities g WHERE g.date = activities.date
           AND g.source='garmin' AND g.strava_id = CAST(SUBSTR(activities.id, 8) AS TEXT)))"""

NEGATIVE_TAGS = ("alcohol", "candy")
TAGS_SINCE = "2026-01-01"
_SHOWN_TAG = "AND COALESCE(t.wrapped_hidden, 0) = 0"   # tags you keep out of every Wrapped (Habits → the tag)          # tags before this weren't tracked properly — never counted
BIKE_WORDS = ("bici", "bike", "bicycle", "cycl", "gravel", "ciclo", "velo")
RIDE_TYPES = "(activity_type LIKE '%cycl%' OR activity_type LIKE '%bik%' OR activity_type LIKE '%gravel%') AND activity_type NOT LIKE 'indoor%' AND activity_type NOT LIKE 'virtual%'"
RUN_TYPES = "(activity_type LIKE '%run%')"
VERB = [("run", "You ran"), ("cycl", "You rode"), ("bik", "You rode"), ("swim", "You swam"), ("hik", "You hiked"),
        ("walk", "You walked"), ("tennis", "You played tennis"), ("ski", "You skied")]
ORD = {1: "st", 2: "nd", 3: "rd"}


def _q(conn, sql: str, params: tuple = ()) -> list:
    try:
        return conn.execute(sql, params).fetchall()
    except sqlite3.OperationalError:                 # a table this install doesn't have
        return []


def _one(conn, sql: str, params: tuple = ()):
    rows = _q(conn, sql, params)
    return rows[0] if rows else None


def ordinal(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else ORD.get(n % 10, 'th')}"


def _bday(birth: date, year: int) -> date:
    try:
        return date(year, birth.month, birth.day)
    except ValueError:                               # 29 Feb
        return date(year, 3, 1)


def _year_later(d: date) -> date:
    try:
        return d.replace(year=d.year + 1)
    except ValueError:
        return d.replace(year=d.year + 1, day=28)


def ensure(conn) -> None:
    """life_events.wrapped and tags.wrapped_hidden on installs that predate them."""
    for sql in ("ALTER TABLE life_events ADD COLUMN wrapped TEXT",
                "ALTER TABLE tags ADD COLUMN wrapped_hidden INTEGER NOT NULL DEFAULT 0"):   # a tag kept out of every Wrapped
        try:
            conn.execute(sql)
            conn.commit()
        except sqlite3.OperationalError:
            pass


def event_mode(ev) -> str:
    """hide | day | cycling | running — the event's own choice, else a loss is hidden and a bike looks at the rides."""
    keys = ev.keys() if hasattr(ev, "keys") else ev
    mode = ev["wrapped"] if "wrapped" in keys else None
    if mode:
        return mode
    if ev["type"] == "loss":
        return "hide"
    label = (ev["label"] or "").lower()
    return "cycling" if any(w in label for w in BIKE_WORDS) else "day"


def _shown_events(conn, s: str, e: str) -> list:
    return [ev for ev in _q(conn, "SELECT * FROM life_events WHERE event_date BETWEEN ? AND ? ORDER BY event_date", (s, e))
            if event_mode(ev) != "hide"]


def _birth(conn) -> date | None:
    r = _one(conn, "SELECT birthdate FROM user_profile WHERE id = 1")
    try:
        return date.fromisoformat(r[0]) if r and r[0] else None
    except ValueError:
        return None


def _first_day(conn) -> date | None:
    firsts = [r[0] for t in ("days", "daily_stats", "activities")
              for r in _q(conn, f"SELECT MIN(date) FROM {t}") if r[0]]
    return date.fromisoformat(min(firsts)[:10]) if firsts else None


def _recorded(conn, s: str, e: str) -> int:
    """Days with anything in them (a mood, steps, an activity)."""
    r = _one(conn, """SELECT COUNT(*) FROM (
                        SELECT date FROM days WHERE date BETWEEN ? AND ? AND (mood IS NOT NULL OR energy IS NOT NULL)
                        UNION SELECT date FROM daily_stats WHERE date BETWEEN ? AND ? AND steps > 0
                        UNION SELECT date FROM activities WHERE date BETWEEN ? AND ?)""", (s, e, s, e, s, e))
    return r[0] if r else 0


# ── Occasions ─────────────────────────────────────────────────────────────────

def resolve(conn, key: str, today: date | None = None) -> dict | None:
    """key → {key, kind, title, sub, start, end, so_far}. None if it doesn't exist."""
    today = today or date.today()
    kind, _, arg = key.partition(":")
    try:
        if kind == "year":
            y = int(arg)
            start, end = date(y, 1, 1), date(y, 12, 31)
            title, sub = str(y), "Your year"
        elif kind == "decade":
            y = int(arg) // 10 * 10
            start, end = date(y, 1, 1), date(y + 9, 12, 31)
            title, sub = f"The {y}s", "Ten years"
        elif kind in ("birthday", "age"):
            birth = _birth(conn)
            if not birth:
                return None
            a = int(arg)
            if kind == "birthday":
                start, end = _bday(birth, birth.year + a), _bday(birth, birth.year + a + 1) - timedelta(days=1)
                title, sub = f"Your {ordinal(a + 1)} year", f"Age {a}"
            else:
                a = a // 10 * 10
                start, end = _bday(birth, birth.year + a), _bday(birth, birth.year + a + 10) - timedelta(days=1)
                title, sub = f"Your {a}s", f"Age {a}–{a + 9}"
        elif kind == "event":
            ev = _one(conn, "SELECT * FROM life_events WHERE id = ?", (int(arg),))
            if not ev or event_mode(ev) == "hide":
                return None
            start = date.fromisoformat(ev["event_date"][:10])
            end = _year_later(start) - timedelta(days=1)
            title, sub = ev["label"], f"One year ago · {start.strftime('%-d %B %Y')}"
        else:
            return None
    except ValueError:
        return None
    if start > today:
        return None
    out = {"key": key, "kind": kind, "title": title, "sub": sub, "start": start.isoformat(),
           "end": end.isoformat(), "so_far": end >= today}
    if kind == "event":
        out["mode"] = event_mode(ev)
        out["event_id"] = ev["id"]
    return out


def occasions(conn, today: date | None = None) -> list[dict]:
    """Every Wrapped there is to open, newest first within each kind; windows with too little data are left out."""
    today = today or date.today()
    first = _first_day(conn)
    if not first:
        return []
    keys: list[str] = [f"year:{y}" for y in range(today.year, first.year - 1, -1)]
    birth = _birth(conn)
    if birth:
        age_now = today.year - birth.year - ((today.month, today.day) < (birth.month, birth.day))
        age_first = first.year - birth.year - ((first.month, first.day) < (birth.month, birth.day))
        keys += [f"birthday:{a}" for a in range(age_now, max(age_first, 0) - 1, -1)]
        keys += [f"age:{a}" for a in range(age_now // 10 * 10, max(age_first, 0) // 10 * 10 - 1, -10)]
    keys += [f"decade:{y}" for y in range(today.year // 10 * 10, first.year // 10 * 10 - 1, -10)]
    for ev in _q(conn, "SELECT * FROM life_events WHERE event_date >= ? ORDER BY event_date DESC",
                 ((first - timedelta(days=1)).isoformat(),)):
        if event_mode(ev) != "hide" and _year_later(date.fromisoformat(ev["event_date"][:10])) <= today:
            keys.append(f"event:{ev['id']}")
    out = []
    for k in keys:
        o = resolve(conn, k, today)
        if o and (o["kind"] == "event"
                  or _recorded(conn, o["start"], min(o["end"], today.isoformat())) >= MIN_DAYS):
            o["fresh"] = _is_fresh(o, today)
            out.append(o)
    return out


def _is_fresh(o: dict, today: date) -> bool:
    end = date.fromisoformat(o["end"])
    if o["kind"] == "year":
        return date(end.year, 12, 20) <= today <= date(end.year + 1, 1, FRESH_DAYS)
    return 0 < (today - end).days <= FRESH_DAYS      # birthday, event, decade, age: just ended


def pick_fresh(occ: list[dict]) -> dict | None:
    """The one Wrapped Today offers right now, if any (an event or birthday beats the calendar year)."""
    rank = {"event": 0, "birthday": 1, "age": 2, "decade": 3, "year": 4}
    live = [o for o in occ if o["fresh"]]
    return min(live, key=lambda o: rank[o["kind"]]) if live else None


# ── Cards ─────────────────────────────────────────────────────────────────────

def _fmt(n: float | int | None) -> str:
    return "—" if n is None else f"{round(n):,}"


def _vs(cur, prev, what: str) -> str | None:
    if not cur or not prev:
        return None
    p = round((cur - prev) / prev * 100)
    if p == 0:
        return f"Same as the {what} before"
    return f"{'+' if p > 0 else '−'}{abs(p)} % on the {what} before"


def _sport(t: str | None) -> str:
    return (t or "activity").replace("_", " ").capitalize()


def _day(d: str) -> str:
    return date.fromisoformat(d).strftime("%-d %b %Y")


def _card(id_: str, eyebrow: str, value, unit: str = "", line: str = "", **kw) -> dict:
    return {"id": id_, "eyebrow": eyebrow, "value": value, "unit": unit, "line": line,
            "sub": kw.get("sub"), "items": kw.get("items", []), "href": kw.get("href"), "photo": kw.get("photo")}


def cards(conn, occ: dict, chess_conn=None, today: date | None = None) -> list[dict]:
    today = today or date.today()
    if occ["kind"] == "event":
        return event_cards(conn, occ, today)
    s = occ["start"]
    e = min(occ["end"], (today - timedelta(days=1)).isoformat()) if occ["so_far"] else occ["end"]
    length = (date.fromisoformat(e) - date.fromisoformat(s)).days + 1
    ps = (date.fromisoformat(s) - timedelta(days=length)).isoformat()
    pe = (date.fromisoformat(s) - timedelta(days=1)).isoformat()
    what = {"year": "year", "birthday": "year", "event": "year", "decade": "ten years", "age": "ten years"}[occ["kind"]]
    out: list[dict] = []

    n_days = _recorded(conn, s, e)
    out.append(_card("cover", occ["sub"], occ["title"], line=f"{_day(s)} – {_day(e)}" + (" · so far" if occ["so_far"] else ""),
                     sub=f"{n_days:,} days in Daybook"))

    # Steps
    st = _one(conn, "SELECT SUM(steps), AVG(steps), COUNT(*), SUM(steps >= 10000) FROM daily_stats WHERE date BETWEEN ? AND ? AND steps > 0", (s, e))
    if st and st[2]:
        prev = _one(conn, "SELECT AVG(steps) FROM daily_stats WHERE date BETWEEN ? AND ? AND steps > 0", (ps, pe))
        best = _one(conn, "SELECT date, steps FROM daily_stats WHERE date BETWEEN ? AND ? ORDER BY steps DESC LIMIT 1", (s, e))
        km = st[0] * STEP_M / 1000
        out.append(_card("steps", "You walked", _fmt(st[0]), "steps",
                         f"≈ {_fmt(km)} km · {_fmt(st[1])} a day" + (f" · {st[3]} days over 10k" if st[3] else ""),
                         sub=_vs(st[1], prev[0] if prev else None, what),
                         items=[{"label": "Best day", "value": f"{_fmt(best['steps'])} · {_day(best['date'])}",
                                 "href": f"/day/{best['date']}"}] if best else []))

    # Sport
    a = _one(conn, f"""SELECT COUNT(*), SUM(COALESCE(moving_time_seconds, duration_seconds, 0)), SUM(COALESCE(distance_meters, 0)),
                              SUM(COALESCE(elevation_gain_meters, 0)) FROM activities WHERE date BETWEEN ? AND ? {DEDUP}""", (s, e))
    if a and a[0]:
        prev = _one(conn, f"SELECT SUM(COALESCE(moving_time_seconds, duration_seconds, 0)) FROM activities WHERE date BETWEEN ? AND ? {DEDUP}", (ps, pe))
        top = _q(conn, f"""SELECT activity_type, COUNT(*) n, SUM(COALESCE(moving_time_seconds, duration_seconds, 0)) t
                           FROM activities WHERE date BETWEEN ? AND ? {DEDUP} GROUP BY activity_type ORDER BY t DESC LIMIT 3""", (s, e))
        far = _one(conn, f"""SELECT id, date, name, activity_type, distance_meters FROM activities WHERE date BETWEEN ? AND ? {DEDUP}
                             ORDER BY distance_meters DESC LIMIT 1""", (s, e))
        items = [{"label": _sport(t["activity_type"]), "value": f"{t['n']} · {round(t['t'] / 3600)} h"} for t in top]
        if far and far["distance_meters"]:
            items.append({"label": "Furthest", "value": f"{far['name'] or _sport(far['activity_type'])} · {_fmt(far['distance_meters'] / 1000)} km",
                          "href": f"/activity/{far['id']}"})
        climb = a[3] / EVEREST_M
        line = f"{a[0]:,} activities · {_fmt(a[2] / 1000)} km"
        if climb >= 0.5:
            line += f" · {climb:.1f}× Everest climbed"
        out.append(_card("sport", "You moved for", _fmt(a[1] / 3600), "hours", line,
                         sub=_vs(a[1], prev[0] if prev else None, what), items=items))

    # Bikes
    bk = _bike_rides(conn, s, e)
    if bk:
        per: dict = {}
        for r in bk:
            x = per.setdefault(r["bike_id"], {"km": 0.0, "secs": 0, "rides": 0})
            x["km"] += (r["distance_meters"] or 0) / 1000
            x["secs"] += r["secs"] or 0
            x["rides"] += 1
        names = {r[0]: r[1] for r in _q(conn, "SELECT id, name FROM bikes")}
        order = sorted(per.items(), key=lambda kv: -kv[1]["km"])
        top_id, top = order[0]
        items = [{"label": names.get(i, "Bike"), "value": f"{_fmt(x['km'])} km · {x['rides']} rides"
                  + (f" · {x['km'] / (x['secs'] / 3600):.1f} km/h" if x["secs"] else ""), "href": "/omyra?tab=gear"}
                 for i, x in order]
        out.append(_card("bikes", "Your bike of the year" if occ["kind"] in ("year", "birthday") else "Your bike",
                         names.get(top_id, "Bike"), "", f"{_fmt(top['km'])} km · {top['rides']} rides",
                         items=items[1:] if len(items) > 1 else [], href="/omyra?tab=gear"))

    # Sleep
    sl = _one(conn, "SELECT AVG(duration_seconds), AVG(score), COUNT(*) FROM sleep WHERE date BETWEEN ? AND ? AND duration_seconds > 3600", (s, e))
    if sl and sl[2] >= 7:
        h, m = divmod(round(sl[0] / 60), 60)
        best = _one(conn, "SELECT date, score FROM sleep WHERE date BETWEEN ? AND ? AND score IS NOT NULL ORDER BY score DESC LIMIT 1", (s, e))
        long7 = _one(conn, "SELECT SUM(duration_seconds >= 25200) FROM sleep WHERE date BETWEEN ? AND ? AND duration_seconds > 3600", (s, e))
        out.append(_card("sleep", "You slept", f"{h}h {m:02d}", "a night",
                         f"{_fmt(sl[1])} average score · {long7[0] or 0} of {sl[2]} nights over 7 h" if sl[1] else f"{sl[2]} nights",
                         items=[{"label": "Best night", "value": f"score {best['score']} · {_day(best['date'])}",
                                 "href": f"/day/{best['date']}"}] if best else []))

    # How the days felt
    md = _one(conn, "SELECT AVG(mood), AVG(energy), COUNT(mood) FROM days WHERE date BETWEEN ? AND ? AND mood IS NOT NULL", (s, e))
    if md and md[2] >= 7:
        months = _q(conn, """SELECT substr(date, 1, 7) m, AVG(mood) v, COUNT(*) n FROM days WHERE date BETWEEN ? AND ? AND mood IS NOT NULL
                             GROUP BY m HAVING n >= 7 ORDER BY v DESC""", (s, e))
        items = []
        if len(months) >= 2:
            items.append({"label": "Brightest month", "value": date.fromisoformat(months[0]["m"] + "-01").strftime("%B %Y")})
        good = _one(conn, "SELECT SUM(mood >= 8) FROM days WHERE date BETWEEN ? AND ?", (s, e))
        out.append(_card("mood", "Your days felt", f"{md[0]:.1f}", "/ 10",
                         f"{md[2]:,} days rated · energy {md[1]:.1f}" + (f" · {good[0]} days of 8 or more" if good and good[0] else ""),
                         items=items))

    # Habits
    ts = max(s, TAGS_SINCE)
    tags = _q(conn, f"""SELECT t.slug, t.name, COUNT(DISTINCT dt.date) n FROM day_tags dt JOIN tags t ON t.id = dt.tag_id
                        WHERE dt.date BETWEEN ? AND ? {_SHOWN_TAG} GROUP BY t.id ORDER BY n DESC""", (ts, e)) if ts <= e else []
    if tags:
        logged = _one(conn, "SELECT COUNT(DISTINCT date) FROM day_tags WHERE date BETWEEN ? AND ?", (ts, e))[0]
        pos = [t for t in tags if t["slug"] not in NEGATIVE_TAGS and t["slug"] != "work"][:5]
        top = pos[0] if pos else tags[0]
        items = [{"label": t["name"], "value": f"{t['n']} days"} for t in pos if t is not top]
        for slug in NEGATIVE_TAGS:
            n = next((t["n"] for t in tags if t["slug"] == slug), 0)
            if logged:
                items.append({"label": f"Without {slug}", "value": f"{logged - n} of {logged} days"})
        out.append(_card("habits", "Your most frequent", top["name"], "",
                         f"{top['n']} days" + (f" · tags since {_day(ts)}" if ts != s else ""), items=items))

    # People
    ppl = _q(conn, """SELECT c.name, COUNT(DISTINCT dc.date) n FROM day_companions dc JOIN contacts c ON c.id = dc.contact_id
                      WHERE dc.date BETWEEN ? AND ? GROUP BY c.id ORDER BY n DESC LIMIT 5""", (s, e))
    if ppl:
        out.append(_card("people", "Most days with", ppl[0]["name"], "", f"{ppl[0]['n']} days together",
                         items=[{"label": p["name"], "value": f"{p['n']} days"} for p in ppl[1:]]))

    # Travel
    trips = _q(conn, """SELECT start_date, end_date, COALESCE(user_name, auto_name) AS name, countries_json, primary_country
                        FROM trips WHERE COALESCE(hidden, 0) = 0 AND start_date BETWEEN ? AND ? ORDER BY start_date""", (s, e))
    if trips:
        seen_before: set[str] = set()
        for t in _q(conn, "SELECT countries_json, primary_country FROM trips WHERE COALESCE(hidden, 0) = 0 AND start_date < ?", (s,)):
            seen_before |= set(_countries(t))
        seen_before |= {r[0] for r in _q(conn, "SELECT country FROM manual_country_visits WHERE first_visit < ?", (s,)) if r[0]}
        countries: list[str] = []
        nights = 0
        longest = None
        for t in trips:
            for c in _countries(t):
                if c not in countries:
                    countries.append(c)
            n = (date.fromisoformat(t["end_date"]) - date.fromisoformat(t["start_date"])).days + 1
            nights += n
            if not longest or n > longest[1]:
                longest = (t, n)
        new = [c for c in countries if c not in seen_before]
        items = [{"label": "Longest", "value": f"{longest[0]['name'] or 'Trip'} · {longest[1]} nights",
                  "href": f"/explore/trip/{longest[0]['start_date']}/{longest[0]['end_date']}"}]
        if new:
            items.append({"label": "First time in", "value": ", ".join(new[:4]) + (f" +{len(new) - 4}" if len(new) > 4 else "")})
        out.append(_card("travel", "You travelled", str(len(trips)), "trips" if len(trips) != 1 else "trip",
                         f"{nights} nights away · {len(countries)} {'country' if len(countries) == 1 else 'countries'}",
                         items=items))

    # Flying
    fl = _one(conn, "SELECT COUNT(*), SUM(COALESCE(block_seconds, 0)) FROM flights WHERE date BETWEEN ? AND ? AND COALESCE(is_sim, 0) = 0", (s, e))
    if fl and fl[0]:
        route = _one(conn, """SELECT dep_iata || '–' || arr_iata r, COUNT(*) n FROM flights WHERE date BETWEEN ? AND ? AND COALESCE(is_sim, 0) = 0
                              AND dep_iata IS NOT NULL GROUP BY r ORDER BY n DESC LIMIT 1""", (s, e))
        apts = _one(conn, """SELECT COUNT(*) FROM (SELECT dep_iata a FROM flights WHERE date BETWEEN ? AND ? AND COALESCE(is_sim, 0) = 0
                             UNION SELECT arr_iata FROM flights WHERE date BETWEEN ? AND ? AND COALESCE(is_sim, 0) = 0)""", (s, e, s, e))
        items = [{"label": "Most flown", "value": f"{route['r']} · {route['n']}×"}] if route else []
        out.append(_card("flying", "You flew", _fmt(fl[0]), "sectors",
                         f"{_fmt(fl[1] / 3600)} block hours · {apts[0] if apts else 0} airports", items=items))

    # Books, places to eat, songs
    books = _q(conn, "SELECT title, author, rating FROM books WHERE date_finished BETWEEN ? AND ? ORDER BY COALESCE(rating, 0) DESC, date_finished", (s, e))
    rest = _q(conn, "SELECT name, city, rating_mf FROM restaurants WHERE date_visited BETWEEN ? AND ? ORDER BY COALESCE(rating_mf, 0) DESC", (s, e))
    songs = _q(conn, "SELECT title, artist FROM songs WHERE date BETWEEN ? AND ? ORDER BY COALESCE(rating, 0) DESC, date", (s, e))
    if books or rest or songs:
        items = []
        if books:
            items.append({"label": "Best book", "value": f"{books[0]['title']} · {books[0]['author']}"})
        if rest:
            items.append({"label": "Best table", "value": rest[0]["name"] + (f" · {rest[0]['city']}" if rest[0]["city"] else "")})
        if songs:
            items.append({"label": "Song", "value": songs[0]["title"] + (f" · {songs[0]['artist']}" if songs[0]["artist"] else "")})
        parts = [f"{len(books)} books" if books else None, f"{len(rest)} places to eat" if rest else None,
                 f"{len(songs)} songs" if songs else None]
        lead = ("books", len(books), "books read") if books else ("rest", len(rest), "new tables") if rest else ("songs", len(songs), "songs")
        out.append(_card("culture", "You read, ate and listened", str(lead[1]), lead[2],
                         " · ".join(p for p in parts if p), items=items))

    # Milestones
    evs = _shown_events(conn, s, e)
    if evs:
        out.append(_card("milestones", "Milestones", str(len(evs)), "moments that mattered", "",
                         items=[{"label": _day(ev["event_date"]), "value": ev["label"], "href": f"/day/{ev['event_date'][:10]}"}
                                for ev in evs[:6]]))

    # Chess
    if chess_conn is not None:
        g = _one(chess_conn, """SELECT COUNT(*), SUM(result = 'win'), SUM(result = 'loss') FROM games
                                WHERE local_date BETWEEN ? AND ? AND rated = 1""", (s, e))
        if g and g[0]:
            r = _q(chess_conn, """SELECT my_rating FROM games WHERE local_date BETWEEN ? AND ? AND time_control = '600'
                                  AND my_rating IS NOT NULL ORDER BY end_time""", (s, e))
            pz = _one(chess_conn, "SELECT COUNT(*) FROM puzzle_reviews WHERE substr(reviewed_at, 1, 10) BETWEEN ? AND ?", (s, e))
            items = []
            if len(r) >= 2:
                items.append({"label": "Rapid", "value": f"{r[0][0]} → {r[-1][0]} (peak {max(x[0] for x in r)})"})
            if pz and pz[0]:
                items.append({"label": "Puzzles", "value": f"{pz[0]:,} solved from your own games"})
            out.append(_card("chess", "You played", _fmt(g[0]), "games of chess",
                             f"{g[1] or 0} won · {g[2] or 0} lost", items=items, href="/chess/progress"))

    # The best day
    bd = _one(conn, """SELECT d.date, d.mood, d.energy FROM days d WHERE d.date BETWEEN ? AND ? AND d.mood IS NOT NULL
                       ORDER BY d.mood DESC, COALESCE(d.energy, 0) DESC, d.date DESC LIMIT 1""", (s, e))
    if bd:
        what_ = [r[0] for r in _q(conn, f"""SELECT t.name FROM day_tags dt JOIN tags t ON t.id = dt.tag_id
                                            WHERE dt.date = ? AND dt.date >= ? AND t.slug != 'work' {_SHOWN_TAG} LIMIT 4""",
                                  (bd["date"], TAGS_SINCE))]
        with_ = [r[0] for r in _q(conn, """SELECT c.name FROM day_companions dc JOIN contacts c ON c.id = dc.contact_id
                                           WHERE dc.date = ? LIMIT 3""", (bd["date"],))]
        line = " · ".join(x for x in [", ".join(what_), ("with " + ", ".join(with_)) if with_ else ""] if x)
        out.append(_card("best", "Your best day", date.fromisoformat(bd["date"]).strftime("%-d %B"), "",
                         line or f"mood {bd['mood']}/10", sub=f"mood {bd['mood']} · energy {bd['energy'] or '—'}",
                         href=f"/day/{bd['date']}", photo=_day_photo(conn, bd["date"])))
    return out


def _bike_rides(conn, s: str, e: str) -> list[dict]:
    """Rides in the window that were on one of my bikes (domains/training/bikes)."""
    try:
        from domains.training.bikes import rides
        return [r for r in rides(conn, s, e) if r["bike_id"]]
    except sqlite3.OperationalError:                 # no bikes table yet
        return []


def _event_bike(conn, d: str):
    """The bike whose use starts within 30 days of the event — "second bicycle" → that bike."""
    a = (date.fromisoformat(d) - timedelta(days=30)).isoformat()
    b = (date.fromisoformat(d) + timedelta(days=30)).isoformat()
    return _one(conn, "SELECT * FROM bikes WHERE used_from BETWEEN ? AND ? ORDER BY abs(julianday(used_from) - julianday(?)) LIMIT 1",
                (a, b, d))


def _inline(sql: str, ids: list[str]) -> str:
    """Bind ids into an IN (…) clause (ids are activity ids from our own DB, quoted)."""
    for i in ids:
        sql = sql.replace("?", "'" + str(i).replace("'", "''") + "'", 1)
    return sql


def _day_photo(conn, d: str) -> str | None:
    r = _one(conn, "SELECT photo_path FROM days WHERE date = ?", (d,))
    return f"/photos/{r[0]}" if r and r[0] else None


def _verb(t: str | None) -> str:
    t = (t or "").lower()
    return next((v for k, v in VERB if k in t), "You moved")


def _dur(sec: float | None) -> str:
    if not sec:
        return ""
    h, m = divmod(round(sec / 60), 60)
    return f"{h}:{m:02d} h" if h else f"{m} min"


def _activity_card(a, id_: str, eyebrow: str) -> dict:
    km = (a["distance_meters"] or 0) / 1000
    sec = a["moving_time_seconds"] or a["duration_seconds"]
    bits = [_dur(sec)]
    if km and sec and "run" in (a["activity_type"] or ""):
        p = sec / km
        bits.append(f"{int(p // 60)}:{round(p % 60):02d} /km")
    elif km and sec:
        bits.append(f"{km / (sec / 3600):.1f} km/h")
    if a["elevation_gain_meters"]:
        bits.append(f"↑ {_fmt(a['elevation_gain_meters'])} m")
    if a["avg_heart_rate"]:
        bits.append(f"{round(a['avg_heart_rate'])} bpm")
    value, unit = (f"{km:.1f}".rstrip("0").rstrip("."), "km") if km >= 1 else (_dur(sec), "")
    return _card(id_, eyebrow, value, unit, " · ".join(b for b in bits if b),
                 sub=a["name"], href=f"/activity/{a['id']}")


def event_cards(conn, occ: dict, today: date) -> list[dict]:
    """The day it happened — and, for a bike or running shoes, what came of it in the year since."""
    ev = _one(conn, "SELECT * FROM life_events WHERE id = ?", (occ["event_id"],))
    d = ev["event_date"][:10]
    out: list[dict] = []
    photo = (f"/photos/life_events/{ev['photo_path'].split('/')[-1]}" if ev["photo_path"] else None) or _day_photo(conn, d)
    out.append(_card("cover", occ["sub"], ev["label"], line=date.fromisoformat(d).strftime("%A %-d %B %Y"),
                     sub=ev["notes"] or None, photo=photo))

    # The day: its main activity (the longest — for a running event, its run)
    pref = RUN_TYPES if occ["mode"] == "running" else RIDE_TYPES if occ["mode"] == "cycling" else "1"
    a = _one(conn, f"""SELECT * FROM activities WHERE date = ? {DEDUP}
                       ORDER BY ({pref}) DESC, COALESCE(moving_time_seconds, duration_seconds, 0) DESC LIMIT 1""", (d,))
    if a:
        out.append(_activity_card(a, "day_activity", f"That day · {_verb(a['activity_type'])}"))

    # Where, who with, the weather
    trip = _one(conn, """SELECT start_date, end_date, COALESCE(user_name, auto_name) AS name, cities_json FROM trips
                         WHERE COALESCE(hidden, 0) = 0 AND ? BETWEEN start_date AND end_date""", (d,))
    ppl = [r[0] for r in _q(conn, """SELECT c.name FROM day_companions dc JOIN contacts c ON c.id = dc.contact_id
                                     WHERE dc.date = ?""", (d,))]
    wx = _one(conn, "SELECT temp_max, condition, precipitation FROM weather WHERE date = ?", (d,))
    items = []
    if ppl:
        items.append({"label": "With", "value": ", ".join(ppl[:5])})
    if wx and wx["temp_max"] is not None:
        items.append({"label": "Weather", "value": f"{round(wx['temp_max'])}°" + (f" · {wx['condition'].replace('_', ' ')}" if wx["condition"] else "")})
    if trip or items:
        city = None
        if trip:
            try:
                city = (json.loads(trip["cities_json"] or "[]") or [None])[0]
            except ValueError:
                city = None
        out.append(_card("day_where", "Where you were", city or (trip["name"] if trip else "Home"), "",
                         trip["name"] if trip and city else "", items=items,
                         href=f"/explore/trip/{trip['start_date']}/{trip['end_date']}" if trip else f"/day/{d}"))

    # How it felt
    day = _one(conn, "SELECT mood, energy, photo_caption FROM days WHERE date = ?", (d,))
    if day and day["mood"]:
        out.append(_card("day_felt", "How it felt", str(day["mood"]), "/ 10",
                         f"energy {day['energy']}" if day["energy"] else "", sub=day["photo_caption"] or None,
                         href=f"/day/{d}", photo=_day_photo(conn, d) if photo != _day_photo(conn, d) else None))

    # The year since — only for what the event started (a bike, running)
    if occ["mode"] in ("cycling", "running"):
        kinds = RIDE_TYPES if occ["mode"] == "cycling" else RUN_TYPES
        s = d
        e = min(occ["end"], (today - timedelta(days=1)).isoformat())
        bike = _event_bike(conn, d) if occ["mode"] == "cycling" else None
        if bike:                                         # the bike this event brought: only its rides
            ids = [r["id"] for r in _bike_rides(conn, s, e) if r["bike_id"] == bike["id"]]
            kinds = f"id IN ({','.join('?' * len(ids))})" if ids else "0"
            kinds = _inline(kinds, ids)
        t = _one(conn, f"""SELECT COUNT(*), SUM(COALESCE(moving_time_seconds, duration_seconds, 0)), SUM(COALESCE(distance_meters, 0)),
                                  SUM(COALESCE(elevation_gain_meters, 0)) FROM activities WHERE date BETWEEN ? AND ? AND {kinds} {DEDUP}""", (s, e))
        if t and t[0]:
            what = "rides" if occ["mode"] == "cycling" else "runs"
            climb = t[3] / EVEREST_M
            line = f"{t[0]} {what} · {_fmt(t[1] / 3600)} hours"
            if climb >= 0.5:
                line += f" · {climb:.1f}× Everest"
            months = _q(conn, f"""SELECT substr(date, 1, 7) m, SUM(COALESCE(distance_meters, 0)) km FROM activities
                                  WHERE date BETWEEN ? AND ? AND {kinds} {DEDUP} GROUP BY m ORDER BY km DESC LIMIT 1""", (s, e))
            items = [{"label": "Biggest month", "value": f"{date.fromisoformat(months[0]['m'] + '-01').strftime('%B %Y')} · {_fmt(months[0]['km'] / 1000)} km"}] if months else []
            out.append(_card("since", f"In the year since · {what}" + (f" on the {bike['name']}" if bike else ""),
                             _fmt(t[2] / 1000), "km", line, items=items, href="/omyra?tab=gear" if bike else None))
            far = _one(conn, f"SELECT * FROM activities WHERE date BETWEEN ? AND ? AND {kinds} {DEDUP} ORDER BY distance_meters DESC LIMIT 1", (s, e))
            high = _one(conn, f"SELECT * FROM activities WHERE date BETWEEN ? AND ? AND {kinds} {DEDUP} ORDER BY elevation_gain_meters DESC LIMIT 1", (s, e))
            if far:
                out.append(_activity_card(far, "since_far", f"Your longest {what[:-1]}"))
            if high and far and high["id"] != far["id"] and (high["elevation_gain_meters"] or 0) > 300:
                c = _activity_card(high, "since_climb", "Your biggest climb")
                c["value"], c["unit"] = _fmt(high["elevation_gain_meters"]), "m up"
                out.append(c)
    return out


def _countries(t) -> list[str]:
    try:
        cs = json.loads(t["countries_json"] or "[]")
    except ValueError:
        cs = []
    return [c for c in (cs or ([t["primary_country"]] if t["primary_country"] else [])) if c]


def wrapped(conn, key: str, chess_conn=None, today: date | None = None) -> dict | None:
    occ = resolve(conn, key, today)
    if not occ:
        return None
    return {**occ, "cards": cards(conn, occ, chess_conn, today)}
