"""Coll: course packs built offline (fixture GPX + a cached Overpass answer), the pack format,
course storage and the build queue, the settings document, the device token, ride upload."""

import json
import os
import shutil
import sqlite3
import struct
import unittest
from datetime import date, datetime, timedelta

from domains.coll import courses as C
from domains.coll import settings as S
from domains.coll import fuel as F
from domains.coll import packread
from domains.coll import rides as R
from domains.coll.coursepack import osm
from domains.coll.coursepack import gpx as G
from infrastructure.db.migrate_coll import migrate as migrate_coll
from tests.helpers import tmpdir

# A junction near Inca: the course rides east on Ma-1 for ~430 m, then turns left (north)
# onto Ma-2 for ~440 m. Ma-1 carries on east past the junction, so it is a real choice.
LAT0, LON0 = 39.7200, 2.9100
DLAT, DLON = 0.001, 0.0013            # ~111 m north, ~111 m east at this latitude


def _pt(i_east, j_north):
    return LAT0 + j_north * DLAT, LON0 + i_east * DLON


COURSE = [_pt(i, 0) for i in range(5)] + [_pt(4, j) for j in range(1, 5)]
GPX = ('<?xml version="1.0"?><gpx xmlns="http://www.topografix.com/GPX/1/1" version="1.1">'
       '<metadata><name>Inca junction</name></metadata>'
       f'<wpt lat="{_pt(4, 2)[0]}" lon="{_pt(4, 2)[1]}"><name>Water stop</name><sym>Water Source</sym></wpt>'
       f'<wpt lat="{_pt(4, 4)[0]}" lon="{_pt(4, 4)[1]}"><name>Temps tall</name></wpt>'
       '<trk><name>Inca junction</name><trkseg>'
       + "".join(f'<trkpt lat="{la}" lon="{lo}"><ele>{100 + k}</ele></trkpt>' for k, (la, lo) in enumerate(COURSE))
       + '</trkseg></trk></gpx>')


def overpass_answer():
    nodes, way_a, way_b = [], [], []
    for i in range(8):                               # Ma-1, west → east, past the junction at i = 4
        nodes.append({"type": "node", "id": 100 + i, "lat": _pt(i, 0)[0], "lon": _pt(i, 0)[1]})
        way_a.append(100 + i)
    way_b.append(104)
    for j in range(1, 6):                            # Ma-2, from the junction north
        nodes.append({"type": "node", "id": 200 + j, "lat": _pt(4, j)[0], "lon": _pt(4, j)[1]})
        way_b.append(200 + j)
    return {"elements": nodes + [
        {"type": "way", "id": 1, "nodes": way_a, "tags": {"highway": "secondary", "ref": "Ma-1"}},
        {"type": "way", "id": 2, "nodes": way_b, "tags": {"highway": "tertiary", "ref": "Ma-2"}},
    ]}


def seed_cache(cache_dir, gpx_text=GPX):
    """Write the Overpass answer under the keys the builder will ask for."""
    import hashlib
    from domains.coll.coursepack.build import CONTEXT
    pts = G.parse(gpx_text)["points"]
    coords = osm._thin(pts, 100)
    os.makedirs(cache_dir, exist_ok=True)
    for i in range(0, len(coords) - 1, osm.CHUNK_POINTS):
        q = osm._query(coords[i:i + osm.CHUNK_POINTS + 1], CONTEXT)
        with open(os.path.join(cache_dir, hashlib.sha1(q.encode()).hexdigest()[:20] + ".json"), "w") as f:
            json.dump(overpass_answer(), f)


read_pack = packread.read          # the device's reader (firmware Course::loadPack)


def db() -> sqlite3.Connection:
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript("""
        CREATE TABLE race_goals (id INTEGER PRIMARY KEY, name TEXT, race_date TEXT, target_time TEXT);
        CREATE TABLE plan_sessions (id INTEGER PRIMARY KEY, goal_id INTEGER, session_date TEXT, session_type TEXT,
                                    discipline TEXT, intensity_zone TEXT, duration_min INTEGER,
                                    effective_duration_min INTEGER);
        CREATE TABLE nutrition_products (id INTEGER PRIMARY KEY, name TEXT, kind TEXT, carbs_g REAL, sodium_mg REAL,
                                         caffeine_mg REAL, fluid_ml REAL, archived INTEGER DEFAULT 0);
        CREATE TABLE app_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE weight_log (date TEXT PRIMARY KEY, weight_kg REAL NOT NULL);
        CREATE TABLE user_profile (id INTEGER PRIMARY KEY, birthdate TEXT NOT NULL);
        CREATE TABLE athlete_zones (valid_from TEXT, sport TEXT, max_hr INTEGER, threshold_hr INTEGER,
                                    ftp_w REAL, threshold_pace_s_per_km REAL, css_pace_s_per_100m REAL,
                                    zones_json TEXT NOT NULL, PRIMARY KEY (valid_from, sport));
        CREATE TABLE race_nutrition_plans (goal_id INTEGER PRIMARY KEY, plan_json TEXT NOT NULL);
    """)
    migrate_coll(c)
    return c


class Builder(unittest.TestCase):
    def setUp(self):
        self.cache = str(tmpdir())
        seed_cache(self.cache)

    def tearDown(self):
        shutil.rmtree(self.cache, ignore_errors=True)

    def test_turn_at_the_junction_only(self):
        out = C.build_pack(GPX, self.cache, log=lambda m: None)
        turns = out["turns"]
        self.assertEqual(len(turns), 1, turns)
        t = turns[0]
        self.assertEqual(t["kind"], 0)                      # a turn, not a keep / roundabout
        self.assertLess(t["angle"], -60)                    # left
        self.assertEqual(t["road"], "Ma-2")
        self.assertAlmostEqual(t["at"], 4 * 111, delta=40)  # at the junction, ~444 m in
        s = out["summary"]
        self.assertGreater(s["matched_pct"], 95)
        self.assertEqual(s["waypoint_kinds"]["feed"], 1)
        self.assertEqual(s["bytes"], len(out["pack"]))

    def test_pack_round_trip(self):
        out = C.build_pack(GPX, self.cache, log=lambda m: None)
        p = read_pack(out["pack"])
        self.assertEqual(p["name"], "Inca junction")
        self.assertEqual(len(p["points"]), len(COURSE))
        self.assertEqual(p["points"][0][:2], (round(LAT0 * 1e7), round(LON0 * 1e7)))
        self.assertEqual([w[0] for w in p["waypoints"]], [1, 0])          # feed, POI
        self.assertEqual(p["turns"][0][4], "Ma-2")
        self.assertEqual(len(p["roads"]), 2)

    def test_map_positions_from_the_pack(self):
        out = C.build_pack(GPX, self.cache, log=lambda m: None)
        g = packread.geometry(out["pack"])
        (t,) = g["turns"]
        jlat, jlon = _pt(4, 0)
        self.assertLess(abs(t["lat"] - jlat) * 111_000 + abs(t["lon"] - jlon) * 85_600, 50)   # at the junction
        self.assertEqual([w["kind"] for w in g["waypoints"]], ["feed", "poi"])
        self.assertAlmostEqual(g["km"], 0.88, delta=0.05)

    def test_tunnel_elevations_go_into_the_pack(self):
        # 6 km at 50 m spacing; a 200 m spike over 1.5 km in the middle = the hill above a tunnel
        pts = []
        for k in range(121):
            d = k * 50
            ele = 100 + max(0, 200 - abs(d - 3000) * 200 / 750)
            pts.append((LAT0, LON0 + d / 85_600, ele))
        fixed, tunnels = C.corrected_elevations(pts)
        self.assertEqual(len(tunnels), 1)
        self.assertLess(max(fixed), 110)
        self.assertEqual(C.corrected_elevations([(LAT0, LON0, 0.0), (LAT0, LON0 + 0.01, 0.0)]), (None, []))


class Storage(unittest.TestCase):
    def setUp(self):
        self.c = db()
        self.cache = str(tmpdir())
        seed_cache(self.cache)

    def tearDown(self):
        shutil.rmtree(self.cache, ignore_errors=True)

    def test_same_gpx_twice_is_one_course(self):
        a, created = C.create(self.c, None, GPX)
        b, again = C.create(self.c, "Other name", GPX)
        self.assertTrue(created)
        self.assertFalse(again)
        self.assertEqual(a["id"], b["id"])
        self.assertEqual(a["name"], "Inca junction")
        self.assertEqual(a["status"], "pending")

    def test_bad_gpx_is_refused(self):
        with self.assertRaises(Exception):
            C.create(self.c, None, "<gpx")
        with self.assertRaises(ValueError):
            C.create(self.c, None, '<gpx xmlns="http://www.topografix.com/GPX/1/1"><trk><trkseg>'
                                   '<trkpt lat="1" lon="2"/></trkseg></trk></gpx>')

    def test_build_queue(self):
        a, _ = C.create(self.c, None, GPX)
        bad = self.c.execute("INSERT INTO coll_courses (name, gpx, gpx_sha1) VALUES ('Broken', '<gpx/>', 'x')").lastrowid
        self.assertTrue(C.needs_build(self.c))
        self.assertEqual(C.build_next(self.c, self.cache, log=lambda m: None), a["id"])
        self.assertEqual(C.build_next(self.c, self.cache, log=lambda m: None), bad)
        self.assertIsNone(C.build_next(self.c, self.cache, log=lambda m: None))
        ok = C.get(self.c, a["id"])
        self.assertEqual(ok["status"], "ready")
        self.assertEqual(ok["turns"][0]["road"], "Ma-2")
        self.assertTrue(ok["polyline"])
        data, etag = C.pack(self.c, a["id"])
        self.assertEqual(etag, C.sha1(data))
        self.assertEqual(C.get(self.c, bad)["status"], "failed")
        self.assertIsNone(C.pack(self.c, bad))
        self.assertFalse(C.needs_build(self.c))

    def test_recover_requeues_dead_builds_and_old_formats(self):
        a, _ = C.create(self.c, None, GPX)
        C.build_next(self.c, self.cache, log=lambda m: None)
        self.c.execute("UPDATE coll_courses SET pack_format='COL0' WHERE id=?", (a["id"],))
        self.c.execute("INSERT INTO coll_courses (name, gpx, gpx_sha1, status) VALUES ('x', '<gpx/>', 'y', 'building')")
        self.assertEqual(C.recover(self.c), 2)
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM coll_courses WHERE status='pending'").fetchone()[0], 2)

    def test_device_list_and_patch(self):
        a, _ = C.create(self.c, None, GPX)
        C.build_next(self.c, self.cache, log=lambda m: None)
        self.assertEqual([x["id"] for x in C.device_courses(self.c)], [a["id"]])
        C.update(self.c, a["id"], {"on_device": False, "cutoffs": "  ", "pack": b"no"})
        self.assertEqual(C.device_courses(self.c), [])
        self.assertIsNone(C.get(self.c, a["id"])["cutoffs"])
        self.assertTrue(C.rebuild(self.c, a["id"]))
        self.assertTrue(C.delete(self.c, a["id"]))
        self.assertIsNone(C.get(self.c, a["id"]))


class Settings(unittest.TestCase):
    def setUp(self):
        self.c = db()
        self.cache = str(tmpdir())
        seed_cache(self.cache)
        zones = [{"name": "Z1", "min_hr": 0, "max_hr": 136}, {"name": "Z2", "min_hr": 136, "max_hr": 151},
                 {"name": "Z3", "min_hr": 151, "max_hr": 158}, {"name": "Z4", "min_hr": 158, "max_hr": 168},
                 {"name": "Z5", "min_hr": 168, "max_hr": 999}]
        self.c.executescript(f"""
            INSERT INTO weight_log VALUES ('2026-11-01', 85.0), ('2026-11-04', 84.46);
            INSERT INTO user_profile VALUES (1, '1997-11-24');
            INSERT INTO app_settings VALUES ('fitness_age_sex', 'male'), ('timezone', 'Europe/Madrid');
            INSERT INTO athlete_zones (valid_from, sport, max_hr, threshold_hr, zones_json)
                VALUES ('2026-10-25', 'ride', 203, 168, '{json.dumps(zones)}'),
                       ('2026-12-01', 'ride', 203, 180, '[]');
            INSERT INTO race_goals VALUES (10, 'Mallorca 312', '2027-04-24', NULL);
        """)

    def tearDown(self):
        shutil.rmtree(self.cache, ignore_errors=True)

    def test_document(self):
        s = S.build(self.c, today=date(2026, 11, 5))
        self.assertEqual(s["profile"], {"weight_kg": 84.5, "age": 28, "sex": "male"})
        self.assertEqual(s["hr_zones"], [136, 151, 158, 168, 203])        # not the December row
        self.assertEqual(s["timezone"], "Europe/Madrid")
        self.assertIsNone(s["fuel_plan"])
        self.assertIsNone(s["cutoffs"])
        self.assertEqual(S.age_on("1997-11-24", date(2026, 11, 24)), 29)

    def test_race_course_cutoffs(self):
        a, _ = C.create(self.c, None, GPX, goal_id=10)
        C.build_next(self.c, self.cache, log=lambda m: None)
        C.update(self.c, a["id"], {"cutoffs": "Temps tall@13:30; 225@19:00 Sa Granja"})
        s = S.build(self.c, today=date(2026, 11, 5))
        self.assertEqual(s["cutoffs"], "Temps tall@13:30; 225@19:00 Sa Granja")
        self.assertIsNone(S.build(self.c, today=date(2027, 4, 25))["cutoffs"])   # race is over
        S.set_fuel_plan(self.c, "Water:20,Gel:40:25")
        self.assertEqual(S.build(self.c, today=date(2026, 11, 5))["fuel_plan"], "Water:20,Gel:40:25")

    def test_digest_follows_changes(self):
        d1 = S.sync(self.c, today=date(2026, 11, 5))["settings_sha1"]
        self.assertEqual(d1, S.sync(self.c, today=date(2026, 11, 5))["settings_sha1"])
        S.set_fuel_plan(self.c, "Gel:40:25")
        self.assertNotEqual(d1, S.sync(self.c, today=date(2026, 11, 5))["settings_sha1"])

    def test_validation(self):
        self.assertTrue(S.valid_fuel_plan("Water:20,Gel:40:25"))
        for bad in ("", "Gel", "Gel:x", "Gel:40:25:1", ":40"):
            self.assertFalse(S.valid_fuel_plan(bad), bad)
        with self.assertRaises(ValueError):
            S.set_fuel_plan(self.c, "every 20 min")
        self.assertTrue(S.valid_cutoffs("112.5@13:30 Lluc; Temps tall@19:00"))
        self.assertFalse(S.valid_cutoffs("Lluc 13:30"))


def ride_gpx(n: int) -> str:
    """Another valid GPX (a different course each n)."""
    return GPX.replace("<ele>100</ele>", f"<ele>{100 + n * 1000}</ele>")


class PlannedRoutes(unittest.TestCase):
    """Every routed session becomes a Coll course; each one rides with its own fuel plan."""

    def setUp(self):
        self.c = db()
        self.cache = str(tmpdir())
        seed_cache(self.cache)
        self.c.executescript("""
            INSERT INTO race_goals VALUES (10, 'Mallorca 312', '2027-04-24', NULL);
            INSERT INTO plan_sessions VALUES
                (1, 10, '2026-12-06', 'Cycling - Tour day', 'cycling', 'Z2', 240, 240),
                (2, 10, '2026-12-20', 'Cycling - Long ride', 'cycling', 'Z2', 75, 75),
                (3, 10, '2027-02-01', 'Cycling - Long ride', 'cycling', 'Z2', 300, 300),
                (4, 10, '2027-04-24', 'Race Day', 'cycling', 'Z2', 900, 900);
            INSERT INTO nutrition_products (id, name, kind, carbs_g, caffeine_mg, fluid_ml) VALUES
                (1, 'Caffeine gel', 'gel', 25, 100, 0), (2, 'Energy gel (generic)', 'gel', 25, 0, 0),
                (3, 'High-carb drink mix 500ml', 'drink_mix', 80, 0, 500);
            INSERT INTO weight_log VALUES ('2026-11-04', 84.5);
        """)

    def tearDown(self):
        shutil.rmtree(self.cache, ignore_errors=True)

    def build_all(self):
        while C.build_next(self.c, self.cache, log=lambda m: None) is not None:
            pass

    def test_session_gets_a_course_and_follows_new_routes(self):
        cid = C.attach_session(self.c, 1, GPX, "Pyrenees · Day 1")
        self.assertEqual(C.attach_session(self.c, 1, GPX), cid)             # same route: nothing to do
        self.build_all()
        self.assertEqual(C.get(self.c, cid)["status"], "ready")
        self.assertEqual(C.attach_session(self.c, 1, ride_gpx(1)), cid)     # new route: rebuilt
        self.assertEqual(C.get(self.c, cid)["status"], "pending")
        self.assertIsNone(C.attach_session(self.c, 2, "<gpx"))              # unreadable: ignored

    def test_the_same_loop_twice_reuses_the_pack(self):
        a = C.attach_session(self.c, 1, GPX)
        self.build_all()
        b = C.attach_session(self.c, 2, GPX)
        self.assertEqual(C.get(self.c, b)["status"], "ready")
        self.assertEqual(C.pack(self.c, a), C.pack(self.c, b))
        up, created = C.create(self.c, None, GPX)                           # an upload is still its own course
        self.assertTrue(created)

    def test_queue_builds_a_repeated_route_once(self):
        a, b = C.attach_session(self.c, 1, GPX), C.attach_session(self.c, 2, GPX)
        built = []
        from domains.coll import courses as mod
        real = mod.build_pack
        mod.build_pack = lambda *a, **k: built.append(1) or real(*a, **k)
        try:
            self.build_all()
        finally:
            mod.build_pack = real
        self.assertEqual(len(built), 1)
        self.assertEqual(C.pack(self.c, a), C.pack(self.c, b))

    def test_device_window(self):
        ids = {sid: C.attach_session(self.c, sid, ride_gpx(sid)) for sid in (1, 3, 4)}
        up, _ = C.create(self.c, "Home loop", ride_gpx(9))
        self.build_all()
        listed = lambda d: [x["id"] for x in C.device_courses(self.c, today=d)]
        self.assertEqual(listed(date(2026, 11, 20)), [ids[1], ids[4], up["id"]])  # Feb ride: too far ahead
        self.assertEqual(listed(date(2026, 12, 7)), [ids[1], ids[4], up["id"]])   # the day after: still there
        self.assertEqual(listed(date(2026, 12, 8)), [ids[4], up["id"]])
        self.assertEqual(listed(date(2027, 1, 20)), [ids[3], ids[4], up["id"]])
        self.assertEqual(C.get(self.c, ids[4])["goal_id"], 10)                    # race-day route = race course
        self.c.execute("UPDATE coll_courses SET session_id=NULL WHERE id=?", (ids[1],))   # session deleted
        self.assertNotIn(ids[1], listed(date(2026, 12, 6)))
        C.recover(self.c)
        self.assertIsNone(C.get(self.c, ids[1]))

    def test_fuel_follows_the_session_and_your_products(self):
        cid = C.attach_session(self.c, 1, GPX)                               # 4 h, 20 weeks out
        f = F.for_course(self.c, C.get(self.c, cid))
        self.assertEqual(f["source"], "planned session")
        self.assertEqual(f["fuel_plan"], "Gel:25:25,Drink:20")               # 60 g/h, the non-caffeine gel
        self.assertIn("Energy gel (generic)", f["note"])
        F.set_product(self.c, 3)                                             # the 80 g bottle instead
        self.assertEqual(F.for_course(self.c, C.get(self.c, cid))["fuel_plan"], "Bottle:60:80,Drink:20")
        short = C.attach_session(self.c, 2, ride_gpx(2))                     # 75 min: 30 g/h
        self.assertEqual(F.for_course(self.c, C.get(self.c, short))["fuel_plan"], "Bottle:60:80,Drink:20")
        C.update(self.c, cid, {"fuel_plan": "Gel:30:25"})
        self.assertEqual(F.for_course(self.c, C.get(self.c, cid))["source"], "course")

    def test_gut_training_ramps_towards_the_race(self):
        F.set_product(self.c, 2)
        early = F.for_course(self.c, C.get(self.c, C.attach_session(self.c, 1, ride_gpx(1))))   # 20 weeks out
        late = F.for_course(self.c, C.get(self.c, C.attach_session(self.c, 3, ride_gpx(3))))    # 11 weeks out
        race = F.for_course(self.c, C.get(self.c, C.attach_session(self.c, 4, ride_gpx(4))))    # race day
        self.assertIn("60 g/h", early["note"])
        self.assertIn("60 g/h", late["note"])
        self.assertIn("90 g/h", race["note"])
        self.assertEqual(race["fuel_plan"], "Gel:15:25,Drink:20")

    def test_race_nutrition_plan_wins_for_the_race(self):
        from domains.training.race_nutrition import build_race_plan
        plan = build_race_plan({"target_time": "5:30:00"}, weight_kg=84.5)
        self.c.execute("INSERT INTO race_nutrition_plans VALUES (10, ?)", (json.dumps(plan),))
        race = F.for_course(self.c, C.get(self.c, C.attach_session(self.c, 4, GPX)))
        self.assertEqual((race["fuel_plan"], race["source"]), ("Eat:30:40,Drink:20", "race nutrition plan"))

    def test_sync_carries_each_course_plan(self):
        C.attach_session(self.c, 1, GPX)
        self.build_all()
        S.set_fuel_plan(self.c, "Water:20")
        s = S.sync(self.c, today=date(2026, 12, 5))
        self.assertEqual([(x["date"], x["fuel_plan"]) for x in s["courses"]], [("2026-12-06", "Gel:25:25,Drink:20")])


START = 1796461200                    # 2026-12-05 09:00:00 UTC = 10:00 in Madrid


def coll_ride(seconds: int = 1800, start: int = START, name: str = "Ride", pause_at: int | None = None) -> bytes:
    """What Coll writes: 1 point/s along the fixture course and back, HR and cadence, one pause."""
    loop = (COURSE + COURSE[::-1]) * 5                   # ~8.8 km in 30 min
    line = [p for i, p in enumerate(loop) if i == 0 or p != loop[i - 1]]
    pts, out = [], []
    for s in range(seconds):
        f = (s / seconds) * (len(line) - 1)
        i = min(int(f), len(line) - 2)
        a, b = line[i], line[i + 1]
        k = f - i
        pts.append((a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k))
    iso = lambda t: __import__("datetime").datetime.utcfromtimestamp(t).strftime("%Y-%m-%dT%H:%M:%SZ")
    out.append('<?xml version="1.0" encoding="UTF-8"?>\n<gpx version="1.1" creator="Coll" '
               'xmlns="http://www.topografix.com/GPX/1/1" '
               'xmlns:gpxtpx="http://www.garmin.com/xmlschemas/TrackPointExtension/v1">'
               f'<metadata><time>{iso(start)}</time></metadata><trk><name>{name}</name><type>cycling</type><trkseg>')
    for s, (la, lo) in enumerate(pts):
        t = start + s + (300 if pause_at is not None and s >= pause_at else 0)
        if pause_at is not None and s == pause_at:
            out.append("</trkseg><trkseg>")
        out.append(f'<trkpt lat="{la:.6f}" lon="{lo:.6f}"><ele>{100 + 20 * (s / seconds):.1f}</ele><time>{iso(t)}</time>'
                   f'<extensions><power>{150 + s % 7}</power><gpxtpx:TrackPointExtension><gpxtpx:hr>{120 + s % 10}'
                   f'</gpxtpx:hr><gpxtpx:cad>85</gpxtpx:cad></gpxtpx:TrackPointExtension></extensions></trkpt>')
    out.append("</trkseg></trk></gpx>\n")
    return "".join(out).encode()


def clg(gpx: bytes) -> bytes:
    """The same ride as Coll's compact log (firmware ridelog.h / collog.py)."""
    p = R.parse_gpx(gpx)
    t0 = int(p["points"][0][0])
    name = (p["name"] or "").encode()
    b = bytearray(b"CLG1" + struct.pack("<qH", t0, len(name)) + name)
    last_seg = 0
    for t, la, lo, ele, hr, cad, pw, seg in p["points"]:
        flags = 1 | (4 if seg != last_seg else 0)
        last_seg = seg
        b += struct.pack("<IiiiHBBHBB", int(t) - t0, round(la * 1e7), round(lo * 1e7), round(ele * 100), 0,
                         hr or 0, 255 if cad is None else cad, 0xFFFF if pw is None else pw, flags, 9)
    return bytes(b + b"\x01\x02\x03")                 # + half a record, as after a crash


def indoor_clg(start: int, seconds: int, pause_at: int | None = None) -> bytes:
    """A trainer ride as Coll logs it: satellites 255, no fix, the trainer's 10 m/s, 200 W, a GPS-less pause."""
    b = bytearray(b"CLG1" + struct.pack("<qH", start, 0))
    for s in range(seconds):
        t = s + (300 if pause_at is not None and s >= pause_at else 0)
        flags = 4 if pause_at is not None and s == pause_at else 0
        b += struct.pack("<IiiiHBBHBB", t, 0, 0, 0, 1000, 140, 90, 200, flags, 255)
    return bytes(b)


def rides_db() -> sqlite3.Connection:
    c = db()
    c.executescript("""
        DROP TABLE plan_sessions;
        CREATE TABLE plan_sessions (id INTEGER PRIMARY KEY, goal_id INTEGER, session_date TEXT, session_type TEXT,
                                    discipline TEXT, intensity_zone TEXT, duration_min INTEGER,
                                    effective_duration_min INTEGER, status TEXT DEFAULT 'pending',
                                    completed_activity_id TEXT);
        CREATE TABLE days (date TEXT PRIMARY KEY);
        CREATE TABLE activities (id TEXT PRIMARY KEY, date TEXT NOT NULL REFERENCES days(date), source TEXT NOT NULL,
            activity_type TEXT, name TEXT, start_time TEXT, duration_seconds INTEGER, moving_time_seconds INTEGER,
            distance_meters REAL, elevation_gain_meters REAL, avg_heart_rate INTEGER, max_heart_rate INTEGER,
            avg_speed_mps REAL, avg_power_watts INTEGER, calories INTEGER, training_stress_score REAL, polyline TEXT,
            start_lat REAL, start_lng REAL, raw_payload TEXT NOT NULL DEFAULT '{}', user_notes TEXT, user_rating INTEGER,
            updated_at TEXT);
        CREATE TABLE activity_streams (activity_id TEXT, stream_type TEXT, data_json TEXT,
                                       PRIMARY KEY (activity_id, stream_type));
        CREATE TABLE activity_detail (activity_id TEXT PRIMARY KEY, hr_tss REAL);
        CREATE TABLE fueling_logs (id INTEGER PRIMARY KEY, activity_id TEXT, carbs_g REAL);
    """)
    c.execute("PRAGMA foreign_keys=ON")
    return c


class Rides(unittest.TestCase):
    TZ = "Europe/Madrid"

    def setUp(self):
        self.c = rides_db()
        self.gpx = coll_ride(pause_at=900)

    def watch(self, start_local: str, seconds: int, aid: str = "garmin_1") -> None:
        # Garmin stores startTimeGMT (no zone): Madrid is UTC+1 in December
        start_utc = (datetime.fromisoformat(start_local) - timedelta(hours=1)).strftime("%Y-%m-%d %H:%M:%S")
        self.c.execute("INSERT OR IGNORE INTO days VALUES (?)", (start_local[:10],))
        self.c.execute("INSERT INTO activities (id, date, source, activity_type, name, start_time, duration_seconds) "
                       "VALUES (?,?,?,?,?,?,?)", (aid, start_local[:10], "garmin", "cycling", "Morning ride",
                                                  start_utc, seconds))

    def test_a_ride_becomes_an_activity(self):
        r, created = R.ingest(self.c, self.gpx, "2026-12-05T09:00:00Z", self.TZ)
        self.assertTrue(created)
        self.assertEqual((r["activity_id"], r["status"], r["format"]), ("coll_20261205T090000Z", "activity", "gpx"))
        a = self.c.execute("SELECT * FROM activities WHERE id=?", (r["activity_id"],)).fetchone()
        self.assertEqual((a["date"], a["start_time"], a["source"], a["activity_type"]),
                         ("2026-12-05", "2026-12-05 10:00:00", "coll", "cycling"))
        self.assertEqual(a["duration_seconds"], 1799 + 300)                 # elapsed, with the 5 min stop
        self.assertAlmostEqual(a["moving_time_seconds"], 1799, delta=10)   # the stop isn't moving time
        self.assertAlmostEqual(a["distance_meters"], 10 * 880, delta=150)
        self.assertEqual(a["avg_heart_rate"], 124)
        self.assertEqual(a["avg_power_watts"], 153)
        self.assertAlmostEqual(a["calories"], 153 * 1799 / 1000, delta=5)  # kJ of work
        self.assertGreater(a["elevation_gain_meters"], 10)
        st = {k: json.loads(v) for k, v in self.c.execute(
            "SELECT stream_type, data_json FROM activity_streams WHERE activity_id=?", (r["activity_id"],))}
        for k in ("sumduration", "directheartrate", "directspeed", "sumdistance", "directlatitude",
                  "directpower", "directbikecadence", "directelevation", "summovingduration"):
            self.assertEqual(len(st[k]), 1800, k)
        self.assertAlmostEqual(sum(st["directspeed"]) / 1800, 8800 / 1799, delta=0.3)

    def test_resending_is_idempotent(self):
        a, _ = R.ingest(self.c, self.gpx, "2026-12-05T09:00:00Z", self.TZ)
        b, created = R.ingest(self.c, self.gpx, "2026-12-05T09:00:00Z", self.TZ)
        self.assertFalse(created)
        self.assertEqual(a["activity_id"], b["activity_id"])
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM activities").fetchone()[0], 1)

    def test_the_compact_log_gives_the_same_ride(self):
        a, _ = R.ingest(self.c, self.gpx, "gpx", self.TZ)
        R.delete(self.c, a["id"])
        b, _ = R.ingest(self.c, clg(self.gpx), "clg", self.TZ)
        self.assertEqual(b["format"], "clg")
        for k in ("duration_s", "moving_s", "avg_hr", "avg_power", "segments"):
            self.assertEqual(a["summary"][k], b["summary"][k], k)
        self.assertAlmostEqual(a["summary"]["distance_m"], b["summary"]["distance_m"], delta=2)

    def test_named_after_the_course_it_followed(self):
        cache = str(tmpdir())
        seed_cache(cache)
        try:
            up, _ = C.create(self.c, "Inca loop", GPX)
            while C.build_next(self.c, cache, log=lambda m: None) is not None:
                pass
        finally:
            shutil.rmtree(cache, ignore_errors=True)
        r, _ = R.ingest(self.c, self.gpx, "a", self.TZ)                     # Coll called it "Ride": the map says
        self.assertEqual((r["name"], r["course_id"], r["summary"]["course"]["how"]), ("Inca loop", up["id"], "map"))
        r2, _ = R.ingest(self.c, coll_ride(start=START + 86400, name="inca LOOP"), "b", self.TZ)
        self.assertEqual(r2["summary"]["course"]["how"], "name")

    def test_the_watch_copy_wins_when_it_comes_later(self):
        r, _ = R.ingest(self.c, self.gpx, "x", self.TZ)
        aid = r["activity_id"]
        self.c.execute("UPDATE activities SET user_notes='felt strong' WHERE id=?", (aid,))
        self.c.execute("INSERT INTO fueling_logs (activity_id, carbs_g) VALUES (?, 60)", (aid,))
        self.c.execute("INSERT INTO activity_detail VALUES (?, 40)", (aid,))
        self.c.execute("INSERT INTO plan_sessions (id, session_date, status, completed_activity_id) "
                       "VALUES (7, '2026-12-05', 'completed', ?)", (aid,))
        self.watch("2026-12-05 10:01:30", 2000)
        self.assertEqual(R.reconcile(self.c, self.TZ, days=100000), [(aid, "garmin_1")])
        self.assertIsNone(self.c.execute("SELECT 1 FROM activities WHERE id=?", (aid,)).fetchone())
        self.assertIsNone(self.c.execute("SELECT 1 FROM activity_detail WHERE activity_id=?", (aid,)).fetchone())
        self.assertEqual(self.c.execute("SELECT user_notes FROM activities WHERE id='garmin_1'").fetchone()[0], "felt strong")
        self.assertEqual(self.c.execute("SELECT activity_id FROM fueling_logs").fetchone()[0], "garmin_1")
        self.assertEqual(self.c.execute("SELECT completed_activity_id FROM plan_sessions").fetchone()[0], "garmin_1")
        ride = R.list_rides(self.c)[0]
        self.assertEqual((ride["status"], ride["activity_id"], ride["activity_name"]), ("merged", "garmin_1", "Morning ride"))

    def test_a_ride_after_the_watch_copy_is_filed_against_it(self):
        self.watch("2026-12-05 09:58:00", 2200)
        r, _ = R.ingest(self.c, self.gpx, "x", self.TZ)
        self.assertEqual((r["status"], r["activity_id"]), ("merged", "garmin_1"))
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM activities WHERE source='coll'").fetchone()[0], 0)
        self.assertTrue(R.delete(self.c, r["id"]))                          # the watch's activity stays
        self.assertIsNotNone(self.c.execute("SELECT 1 FROM activities WHERE id='garmin_1'").fetchone())

    def test_a_watch_that_stopped_early_is_not_a_twin(self):
        self.watch("2026-12-05 10:00:10", 900)                              # half the ride
        r, _ = R.ingest(self.c, self.gpx, "x", self.TZ)
        self.assertEqual(r["status"], "activity")
        self.watch("2026-12-05 12:00:00", 2100, aid="garmin_2")             # a later ride the same day
        self.assertEqual(R.reconcile(self.c, self.TZ, days=100000), [])

    def test_reimport_and_delete(self):
        r, _ = R.ingest(self.c, self.gpx, "x", self.TZ)
        self.c.execute("UPDATE activities SET name='edited' WHERE id=?", (r["activity_id"],))
        again = R.reimport(self.c, r["id"], self.TZ)
        self.assertEqual(again["activity_id"], r["activity_id"])
        self.assertEqual(self.c.execute("SELECT name FROM activities").fetchone()[0], "Ride")
        self.assertTrue(R.delete(self.c, r["id"]))
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM activities").fetchone()[0], 0)
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM activity_streams").fetchone()[0], 0)

    def test_bad_rides_are_refused(self):
        for bad in (b"<gpx", b"<gpx></gpx>", coll_ride(seconds=30)):
            with self.assertRaises(ValueError):
                R.ingest(self.c, bad, None, self.TZ)

    def test_an_indoor_ride_takes_distance_from_the_trainer(self):
        log = indoor_clg(START, 1800, pause_at=900)
        r, created = R.ingest(self.c, log, "indoor", self.TZ)
        self.assertTrue(created)
        self.assertEqual((r["status"], r["format"], r["course_id"], r["name"]), ("activity", "clg", None, "Indoor ride"))
        self.assertTrue(r["summary"]["indoor"])
        a = self.c.execute("SELECT * FROM activities WHERE id=?", (r["activity_id"],)).fetchone()
        self.assertEqual(a["activity_type"], "indoor_cycling")
        self.assertIsNone(a["polyline"])
        self.assertIsNone(a["start_lat"])
        self.assertIsNone(a["elevation_gain_meters"])
        self.assertAlmostEqual(a["distance_meters"], 1799 * 10.0, delta=15)   # 36 km/h × the ride, not the stop
        self.assertAlmostEqual(a["moving_time_seconds"], 1799, delta=5)
        self.assertEqual(a["duration_seconds"], 1799 + 300)
        self.assertEqual(a["avg_power_watts"], 200)
        st = {k for (k,) in self.c.execute("SELECT stream_type FROM activity_streams WHERE activity_id=?",
                                           (r["activity_id"],))}
        self.assertTrue({"sumdistance", "directspeed", "directpower", "directheartrate"} <= st)
        self.assertFalse({"directlatitude", "directelevation"} & st)
        self.assertEqual(r["summary"]["segments"], 2)

    def test_the_watch_indoor_copy_wins(self):
        self.c.execute("INSERT INTO days VALUES ('2026-12-05')")
        self.c.execute("INSERT INTO activities (id, date, source, activity_type, name, start_time, duration_seconds) "
                       "VALUES ('garmin_9','2026-12-05','garmin','indoor_cycling','Trainer','2026-12-05 09:00:20',2090)")
        r, _ = R.ingest(self.c, indoor_clg(START, 1800, pause_at=900), "indoor", self.TZ)
        self.assertEqual((r["status"], r["activity_id"]), ("merged", "garmin_9"))

    def test_calories_from_heart_rate_without_power(self):
        self.assertEqual(R.calories(3600, None, None, {}), None)
        self.assertAlmostEqual(R.calories(3600, 140, None, {"weight": 84, "age": 40, "sex": "male"}), 830, delta=40)
        self.assertEqual(R.calories(3600, 140, 700, {}), 700)


class RoutePath(unittest.TestCase):
    """imported → converted → on Coll (as Coll reports it) → ridden"""

    def test_on_coll_only_when_coll_says_so(self):
        from domains.coll import device_state as D
        c = rides_db()
        cache = str(tmpdir())
        seed_cache(cache)
        try:
            up, _ = C.create(c, "Inca loop", GPX)
            off, _ = C.create(c, "Spare", ride_gpx(5))
            while C.build_next(c, cache, log=lambda m: None) is not None:
                pass
        finally:
            shutil.rmtree(cache, ignore_errors=True)
        C.update(c, off["id"], {"on_device": False})
        course = C.get(c, up["id"])
        listed = {x["id"] for x in C.device_courses(c)}
        self.assertEqual(D.steps(c, course, listed, D.state(c))["on_coll"], "next sync")     # offered, not taken
        D.report(c, {"have": [{"id": up["id"], "pack_sha1": "an older build"}], "battery_pct": 81})
        self.assertEqual(D.steps(c, course, listed, D.state(c))["on_coll"], "old version")
        dev = D.report(c, {"have": [{"id": up["id"], "pack_sha1": course["pack_sha1"]}], "firmware": "0.1"})
        self.assertEqual((dev["firmware"], dev["battery_pct"]), ("0.1", None))
        self.assertEqual(D.steps(c, course, listed, dev)["on_coll"], "yes")
        self.assertEqual(D.steps(c, C.get(c, off["id"]), listed, dev)["on_coll"], "no")
        r, _ = R.ingest(c, coll_ride(), "x", "Europe/Madrid")                              # rides it
        self.assertEqual(D.steps(c, course, listed, dev)["rides"],
                         [{"id": r["id"], "activity_id": r["activity_id"], "status": "activity", "date": "2026-12-05"}])
        with self.assertRaises(ValueError):
            D.report(c, {"have": [{"id": "x"}]})


class Brief(unittest.TestCase):
    """The route as a rider reads it."""

    def test_what_to_carry(self):
        from domains.coll import brief as B
        c = B.carry("Gel:25:25,Drink:20", 240)
        self.assertEqual([(x["name"], x["count"], x["carbs_g"]) for x in c["items"]], [("Gel", 9, 225), ("Drink", 12, None)])
        self.assertEqual((c["carbs_g"], c["carbs_g_h"]), (225, 56))
        self.assertIsNone(B.carry(None, 240))

    def test_cutoffs_by_km_or_waypoint(self):
        from domains.coll import brief as B
        stops = [{"km": 50.8, "kind": "hazard", "name": "Temps tall 312", "off_m": 0}]
        self.assertEqual(B._cutoffs("225@19:00 Sa Granja; Temps tall@13:30", stops),
                         [{"km": 50.8, "at": "13:30", "name": "Temps tall"}, {"km": 225.0, "at": "19:00", "name": "Sa Granja"}])

    def test_your_pace_or_the_model(self):
        from domains.coll import brief as B
        c = rides_db()
        self.assertEqual(B.pace(c, date(2026, 12, 10))["source"], "touring model")
        for i in range(3):
            R.ingest(c, coll_ride(start=START + i * 86400), f"r{i}", "Europe/Madrid")
        c.execute("UPDATE activities SET distance_meters=30000, moving_time_seconds=3600")   # 30 km/h
        p = B.pace(c, date(2026, 12, 10))
        self.assertEqual((p["kmh"], p["rides"], p["source"]), (30.0, 3, "your rides"))

    def test_a_route_brief(self):
        from domains.coll import brief as B
        c = rides_db()
        up, _ = C.create(c, "Inca loop", GPX)
        row = dict(c.execute("SELECT * FROM coll_courses WHERE id=?", (up["id"],)).fetchone())
        b = B.build(c, {**row, "session_date": "2026-12-06"}, "Gel:20:25")
        self.assertAlmostEqual(b["km"], 0.9, delta=0.1)
        self.assertGreater(b["est_minutes"], 0)
        self.assertEqual(b["date"], "2026-12-06")
        self.assertIn("sunset", b["daylight"])
        self.assertEqual(b["along"], [])                                  # not converted yet: no pack


# ── a 30 km route with a climb, ridden: the review, the learning, the weather ─────────────

ROUTE_LAT, ROUTE_LON0 = 39.70, 2.80
M_PER_DEG_LON = 111_320 * __import__("math").cos(__import__("math").radians(ROUTE_LAT))


def _route_ele(km: float) -> float:
    """flat to km 10, up 300 m to km 15 (6 %), down to km 20, flat to km 30"""
    if km <= 10:
        return 100.0
    if km <= 15:
        return 100 + (km - 10) * 60
    if km <= 20:
        return 400 - (km - 15) * 60
    return 100.0


def _route_pt(km: float) -> tuple[float, float]:
    return ROUTE_LAT, ROUTE_LON0 + km * 1000 / M_PER_DEG_LON


def route_gpx(name="Test col") -> str:
    pts = "".join(f'<trkpt lat="{_route_pt(k / 20)[0]:.6f}" lon="{_route_pt(k / 20)[1]:.6f}"><ele>{_route_ele(k / 20):.1f}</ele></trkpt>'
                  for k in range(601))
    return ('<?xml version="1.0"?><gpx xmlns="http://www.topografix.com/GPX/1/1" version="1.1">'
            f'<trk><name>{name}</name><trkseg>{pts}</trkseg></trk></gpx>')


def _speed_kmh(km: float) -> float:
    return 12.0 if 10 < km <= 15 else 40.0 if 15 < km <= 20 else 30.0


def route_ride_log(start=START, name="Test col", fuel_at_timer=(1200, 3000), stop_at_km=10.0, stop_s=300) -> bytes:
    """Coll's .clg of the route: 30 / 12 / 40 / 30 km/h, a 5 min stop at km 10, fuel presses at those timer seconds."""
    b = bytearray(b"CLG1" + struct.pack("<qH", start, len(name.encode())) + name.encode())
    km, t, timer, stopped = 0.0, 0, 0, False
    while km < 30.0:
        if not stopped and km >= stop_at_km:
            t += stop_s
            stopped = True
            flags = 1 | 4
        else:
            flags = 1
        if timer in fuel_at_timer:
            flags |= 8                                   # kFuel, item 0
        la, lo = _route_pt(km)
        v = _speed_kmh(km)
        hr = 160 if 10 < km <= 15 else 130
        b += struct.pack("<IiiiHBBHBB", t, round(la * 1e7), round(lo * 1e7), round(_route_ele(km) * 100),
                         round(v / 3.6 * 100), hr, 85, 0xFFFF, flags, 9)
        km += v / 3600
        t += 1
        timer += 1
    return bytes(b)


def ready_route(c, gpx=None, name="Test col", fuel_plan="Gel:20:25"):
    from domains.training import gpx_course
    gpx = gpx or route_gpx(name)
    up, _ = C.create(c, name, gpx)
    c.execute("UPDATE coll_courses SET status='ready', polyline=?, summary_json=?, fuel_plan=? WHERE id=?",
              (gpx_course.parse(gpx)["polyline"], json.dumps({"km": 30.0}), fuel_plan, up["id"]))
    c.commit()
    return up["id"]


class Review(unittest.TestCase):
    """A ride of a route against its plan."""

    def setUp(self):
        self.c = rides_db()
        self.cid = ready_route(self.c)

    def test_fuel_reminder_by_reminder(self):
        from domains.coll import review as RV
        f = RV.fuel("Gel:20:25,Drink:15", [{"timer": 1200, "item": 0}, {"timer": 3000, "item": 0},
                                            {"timer": 900, "item": 1}], 72 * 60)
        gel, drink = f["items"]
        self.assertEqual((gel["taken"], gel["expected"], gel["on_time"], gel["late"], gel["avg_late_min"]), (2, 3, 1, 1, 10))
        self.assertEqual(gel["overdue_at_end_min"], 2)              # due at 70 min, never taken
        self.assertEqual((drink["taken"], drink["expected"], drink["overdue_at_end_min"]), (1, 4, 42))
        self.assertEqual((f["carbs_g"], f["planned_carbs_g"]), (50, 75))
        self.assertEqual(f["carbs_g_h"], 42)
        self.assertIn({"item": "Gel", "due_min": 70, "taken_min": None, "late_min": None}, f["timeline"])
        self.assertIsNone(RV.fuel(None, [], 3600))

    def test_a_ride_against_its_route(self):
        from domains.coll import review as RV
        ride, _ = R.ingest(self.c, route_ride_log(), "r1", "Europe/Madrid")
        self.assertEqual(ride["course_id"], self.cid)
        self.assertEqual(ride["summary"]["fuel_plan"], "Gel:20:25")
        self.assertEqual([e["timer"] for e in ride["summary"]["fuel_taken"]], [1200, 3000])
        rv = RV.store(self.c, ride["activity_id"], self.cid)
        self.assertAlmostEqual(rv["covered_km"], 30, delta=1)
        self.assertAlmostEqual(rv["moving_min"], 72, delta=3)        # 20 + 25 + 7.5 + 20
        self.assertAlmostEqual(rv["stopped_min"], 5, delta=1)
        self.assertGreater(rv["predicted_min"], rv["moving_min"])   # the touring model is slower than this rider
        self.assertLess(rv["delta_min"], 0)
        self.assertEqual([s["to_km"] for s in rv["sections"]], [15.0, 25.0, 30.0])
        self.assertTrue(all(s["ridden"] for s in rv["sections"]))
        up = rv["climbs"][0]
        self.assertAlmostEqual(up["moving_min"], 25, delta=2)
        self.assertAlmostEqual(up["vam"], 720, delta=60)            # 300 m in 25 min
        self.assertEqual(up["avg_hr"], 160)
        self.assertEqual((rv["fuel"]["source"], rv["fuel"]["items"][0]["taken"]), ("coll", 2))
        got = RV.get(self.c, ride["activity_id"])
        self.assertTrue(got["climbs"][0]["is_best"])
        self.assertEqual(got["rides_of_route"], 1)
        self.assertEqual(RV.rides(self.c, self.cid)[0]["delta_min"], rv["delta_min"])

    def test_the_next_brief_learns_from_it(self):
        from domains.coll import brief as B
        from domains.coll import review as RV
        ride, _ = R.ingest(self.c, route_ride_log(), "r1", "Europe/Madrid")
        RV.store(self.c, ride["activity_id"], self.cid)
        self.assertIsNone(B.learned(self.c, date(2026, 12, 5)))      # not before the ride itself
        lr = B.learned(self.c, date(2026, 12, 6))
        self.assertEqual((lr["rides"], lr["factor"]), (1, 1.2))     # much faster than predicted: capped at +20 %
        p = B.pace(self.c, date(2026, 12, 6))
        self.assertEqual(p["kmh"], round(p["base_kmh"] * 1.2, 1))

    def test_the_watch_ride_of_the_route_is_found(self):
        from domains.coll import review as RV
        ride, _ = R.ingest(self.c, route_ride_log(), "r1", "Europe/Madrid")
        aid = ride["activity_id"]
        self.c.executemany("INSERT INTO days (date) VALUES (?)", [("2026-12-20",), ("2026-12-21",)])
        self.c.execute("""INSERT INTO activities (id, date, source, activity_type, name, start_time, duration_seconds,
                              moving_time_seconds, distance_meters, polyline, raw_payload)
                          SELECT 'g1', '2026-12-20', 'garmin', 'road_biking', 'Morning ride', '2026-12-20 10:00:00',
                                 duration_seconds, moving_time_seconds, distance_meters, polyline, '{}'
                          FROM activities WHERE id=?""", (aid,))
        self.c.execute("INSERT INTO activity_streams SELECT 'g1', stream_type, data_json FROM activity_streams WHERE activity_id=?",
                       (aid,))
        self.c.execute("""INSERT INTO activities (id, date, source, activity_type, name, polyline, raw_payload)
                          VALUES ('g2', '2026-12-21', 'garmin', 'cycling', 'Elsewhere', ?, '{}')""",
                       (__import__("domains.health.geo", fromlist=["encode"]).encode([(41.0, 2.0), (41.01, 2.01)]),))
        self.c.commit()
        RV.scan(self.c, days=3650)
        rows = dict(self.c.execute("SELECT activity_id, course_id FROM coll_reviews").fetchall())
        self.assertEqual(rows["g1"], self.cid)
        self.assertEqual(rows[aid], self.cid)
        self.assertIsNone(rows["g2"])                                # looked at, no route
        self.assertEqual(len(RV.rides(self.c, self.cid)), 2)


class Weather(unittest.TestCase):
    """The forecast along the route at the time you're there."""

    def setUp(self):
        from domains.coll import brief as B
        self.c = rides_db()
        self.cid = ready_route(self.c)
        self.day = date.today().isoformat()
        self.course = B.load(self.c, self.cid)
        self.br = B.build(self.c, {**self.course, "session_date": self.day}, None)

    def fake(self, wind_from=90.0, rain_from_hour=None, temp=15.0):
        def fetch(points, day):
            hours = [f"{day}T{h:02d}:00" for h in range(24)]
            return [{"time": hours, "temperature_2m": [temp - p["ele"] / 150 for _ in hours],
                     "precipitation_probability": [80 if rain_from_hour is not None and h >= rain_from_hour else 5
                                                   for h in range(24)],
                     "precipitation": [0.0] * 24, "wind_speed_10m": [30.0] * 24,
                     "wind_direction_10m": [wind_from] * 24, "wind_gusts_10m": [45.0] * 24} for p in points]
        return fetch

    def test_a_headwind_costs_time(self):
        from domains.coll import weather as W
        w = W.for_course(self.c, {**self.course, "start_time": "08:00"}, self.br, "UTC", fetch=self.fake(90))   # from the east
        self.assertEqual(w["status"], "ok")
        self.assertGreater(w["wind_min"], 5)
        self.assertEqual((w["headwind"][0]["from_km"], w["headwind"][0]["to_km"]), (0, 30))
        self.assertIn("headwind km 0-30", w["line"])
        self.assertLess(w["summits"][0]["temp"], w["temp_max"])      # colder at the top
        tail = W.along(self.c, {**self.course}, self.br, W.raw(self.c, self.course, self.br, refresh=True,
                                                                 fetch=self.fake(270))[0], "08:00", "UTC")
        self.assertLess(tail["wind_min"], 0)
        self.assertTrue(tail["tailwind"])

    def test_rain_and_the_line_coll_shows(self):
        from domains.coll import weather as W
        w = W.for_course(self.c, self.course, self.br, "UTC", fetch=self.fake(0, rain_from_hour=9))
        self.assertIsNotNone(w["rain"])
        self.assertGreater(w["rain"]["from_km"], 0)
        self.assertIn("rain from km", w["line"])
        self.assertEqual(self.c.execute("SELECT line FROM coll_weather WHERE course_id=?", (self.cid,)).fetchone()[0], w["line"])
        self.assertLessEqual(len(w["line"]), 64)

    def test_only_inside_the_forecast(self):
        from domains.coll import weather as W
        from datetime import timedelta
        far = {**self.br, "date": (date.today() + timedelta(days=40)).isoformat()}
        w = W.for_course(self.c, self.course, far, "UTC", fetch=self.fake())
        self.assertEqual(w["status"], "too_far")
        self.assertIn("available_from", w)
        self.assertEqual(W.for_course(self.c, self.course, {**self.br, "date": None}, "UTC")["status"], "no_date")

        def down(points, day):
            raise OSError("offline")
        self.assertEqual(W.for_course(self.c, self.course, self.br, "UTC", fetch=down)["status"], "unavailable")
        W.for_course(self.c, self.course, self.br, "UTC", fetch=self.fake())
        self.assertEqual(W.for_course(self.c, self.course, self.br, "UTC", refresh=True, fetch=down)["status"], "stale")

    def test_wind_physics(self):
        from domains.coll import weather as W
        v0 = 30 / 3.6
        self.assertLess(W.speed_with_wind(v0, 0, 5, 84), v0)
        self.assertGreater(W.speed_with_wind(v0, 0, -5, 84), v0)
        climb = 12 / 3.6
        self.assertGreater(W.speed_with_wind(climb, 6, 5, 84) / climb, W.speed_with_wind(v0, 0, 5, 84) / v0)  # hurts less uphill
        self.assertEqual(W.speed_with_wind(v0, 0, 0.1, 84), v0)

    def test_the_brief_takes_the_wind(self):
        from domains.coll import weather as W
        w = W.for_course(self.c, self.course, self.br, "UTC", fetch=self.fake(90))
        br = dict(self.br)
        W.apply(br, w)
        self.assertEqual(br["est_minutes"], w["riding_min"])
        self.assertTrue(br["daylight"]["with_wind"])
        self.assertEqual(br["est_minutes_still"], self.br["est_minutes"])


class DeviceDebug(unittest.TestCase):
    """Firmware over Wi-Fi, the sync log, the ride screens."""

    def test_firmware_builds(self):
        from domains.coll import firmware as FW
        c, d = db(), tmpdir()
        try:
            with self.assertRaises(ValueError):
                FW.add(c, "0.2.0", b"not an image" * 200, root=d)
            with self.assertRaises(ValueError):
                FW.add(c, "two", b"\xe9" + b"\0" * 2000, root=d)
            for v in ("0.1.0", "0.10.0", "0.2.0", "0.3.0", "0.4.0", "0.5.0"):
                FW.add(c, v, b"\xe9" + v.encode() * 500, notes=f"build {v}", root=d)
            self.assertEqual([f["version"] for f in FW.listing(c)], ["0.10.0", "0.5.0", "0.4.0", "0.3.0", "0.2.0"])
            self.assertFalse(FW.path("0.1.0", d).exists())          # the oldest went
            self.assertEqual(FW.offer(c)["url"], "/coll/firmware/0.10.0")
            self.assertEqual(S.sync(c)["firmware"]["version"], "0.10.0")
            self.assertEqual(FW.state("0.9.1", FW.latest(c)), "update offered")
            self.assertEqual(FW.state("0.10.0", FW.latest(c)), "up to date")
            self.assertEqual(FW.state(None, None), "none")
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_sync_log_grouped_into_syncs(self):
        from domains.coll import device_state as D
        c = db()
        for kind, st in (("auth", 401), ("sync", 200), ("pack", 200), ("ride", 422), ("device", 200), ("auth", 401),
                         ("sync", 200), ("device", 200)):
            D.log(c, kind, st, kind, 100)
        h = D.history(c)
        self.assertEqual(len(h), 2)
        self.assertEqual([x["kind"] for x in h[1]["steps"]], ["auth", "sync", "pack", "ride", "device"])
        self.assertEqual([x["kind"] for x in h[0]["steps"]], ["auth", "sync", "device"])
        self.assertEqual((h[1]["errors"], h[1]["up_bytes"], h[1]["down_bytes"]), (2, 100, 400))

    def test_screens(self):
        c = db()
        self.assertEqual(len(S.parse_screens(S.DEFAULT_SCREENS)), 8)
        for bad in ("list:speed,watts", "map:speed", "list", "list:" + ",".join(["speed"] * 6), "nope", "",
                    ";".join(["map"] * 9)):
            with self.assertRaises(ValueError, msg=bad):
                S.parse_screens(bad)
        before = S.digest(S.build(c))
        self.assertIsNone(S.build(c)["screens"])
        S.set_screens(c, " list:speed,hr ; map ")
        self.assertEqual(S.build(c)["screens"], "list:speed,hr;map")
        self.assertNotEqual(S.digest(S.build(c)), before)              # Coll downloads the settings again
        S.set_screens(c, S.DEFAULT_SCREENS)
        self.assertIsNone(S.build(c)["screens"])
        ids = [f[0] for f in S.FIELDS]
        from pathlib import Path
        src = Path.home() / "Desktop/ciclocomputer/firmware/lib/core/screens.cpp"
        fw = src.read_text() if src.exists() else None
        if fw:                                                         # the same names as the firmware
            import re
            for i in ids:
                self.assertIn(f'{{"{i}", ', fw)
            self.assertEqual(sorted(ids), sorted(re.findall(r'\{"(\w+)", "[A-Z]', fw)))   # and no more
            default = "".join(re.findall(r'"([^"]*)"', fw.split("kDefaultScreens =")[1].split(";\n")[0]))
            self.assertEqual(S.DEFAULT_SCREENS, default)                # the whole default, page for page


class Token(unittest.TestCase):
    def test_closed_without_a_token(self):
        self.assertFalse(S.token_ok("anything", None))
        self.assertFalse(S.token_ok(None, "secret"))
        self.assertFalse(S.token_ok("wrong", "secret"))
        self.assertTrue(S.token_ok("secret", "secret"))

    def test_reads_env_file(self):
        d = tmpdir()
        (d / ".env").write_text("OTHER=1\nCOLL_TOKEN=abc123\n")
        old = os.environ.pop("COLL_TOKEN", None)
        try:
            self.assertEqual(S.expected_token(d / ".env"), "abc123")
        finally:
            if old is not None:
                os.environ["COLL_TOKEN"] = old
            shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()


class OverpassBusy(unittest.TestCase):
    """coursepack.osm: a box the servers keep timing out on is fetched in halves; an 'answer' that is
    really an error (HTML page, timed-out remark) is retried, never taken as a box with no roads."""

    def setUp(self):
        from domains.coll.coursepack import osm
        self.osm = osm
        self._sleep, self._fetch = osm.time.sleep, osm._fetch
        osm.time.sleep = lambda s: None

    def tearDown(self):
        self.osm.time.sleep, self.osm._fetch = self._sleep, self._fetch

    def test_busy_box_is_split(self):
        osm, calls = self.osm, []

        def fetch(query, cache_dir, log, attempts=12):
            calls.append(query)
            import re
            south, west, north, east = map(float, re.search(r"\(([-\d.]+,[-\d.]+,[-\d.]+,[-\d.]+)\)", query)[1].split(","))
            if north - south > 0.03:                   # the big box always times out
                raise osm.Busy("busy")
            return {"elements": [{"type": "way", "id": len(calls), "nodes": [1], "tags": {}},
                                 {"type": "node", "id": 1, "lat": south, "lon": west}]}
        osm._fetch = fetch
        pts = [(39.6 + i * 0.001, 2.6, 0) for i in range(61)]     # ~6 km north–south, one chunk
        nodes, ways = osm.corridor(pts, cache_dir=None, log=lambda m: None)
        self.assertGreater(len(calls), 2)
        self.assertGreaterEqual(len(ways), 2)                      # both halves' roads came back

    def test_error_answers_are_retried(self):
        import io, json as J
        osm = self.osm
        answers = [b"<html>runtime error</html>",
                   J.dumps({"remark": "runtime error: Query timed out in query", "elements": []}).encode(),
                   J.dumps({"elements": [{"type": "node", "id": 7, "lat": 1.0, "lon": 2.0}]}).encode()]

        class R(io.BytesIO):
            def __enter__(self): return self
            def __exit__(self, *a): return False
        real = osm.urllib.request.urlopen
        osm.urllib.request.urlopen = lambda req, timeout=None, context=None: R(answers.pop(0))
        try:
            data = osm._fetch("q-unique-test", None, lambda m: None)
        finally:
            osm.urllib.request.urlopen = real
        self.assertEqual(data["elements"][0]["id"], 7)
        self.assertEqual(answers, [])                              # took three tries, not the first "empty" one


class BuildProgress(unittest.TestCase):
    def test_percent_from_the_log(self):
        from domains.coll.courses import progress_pct as P
        self.assertEqual(P("Mallorca: 313.0 km, 0 waypoints", 0), 0)
        self.assertEqual(P("  roads 1/49", 0), 3)
        p = P("  roads 25/49", 3)
        self.assertEqual(p, 48)
        self.assertEqual(P("  map server maps.mail.ru busy (HTTP Error 504); trying again in 40 s", p), p)
        self.assertEqual(P("  roads 25a: still busy — fetching it in two halves", p), p)
        self.assertEqual(P("  roads 10/49", p), p)                  # never back
        last = P("  roads 49/49", p)
        self.assertEqual(last, 93)
        self.assertEqual(P("matched 98 %", last), 96)
