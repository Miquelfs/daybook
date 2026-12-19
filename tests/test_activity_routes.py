"""The day map's activity tracks: shown when the phone's GPS missed the run, not when it was carried."""

import sqlite3
import tempfile
import unittest
from pathlib import Path

from domains.health.geo import encode
from domains.locations import activity_routes

# a 3 km run heading north from home (Palma)
TRACK = [(39.570 + i * 0.001, 2.650) for i in range(28)]
HOME = (39.570, 2.650)


def phone(points):
    return [{"type": "Feature", "geometry": {"type": "Point", "coordinates": [lng, lat]}, "properties": {}}
            for lat, lng in points]


class ActivityRoutesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "daybook.db"
        con = sqlite3.connect(self.db)
        con.execute("""CREATE TABLE activities (id TEXT, name TEXT, activity_type TEXT, date TEXT, start_time TEXT,
                       duration_seconds REAL, polyline TEXT)""")
        con.execute("CREATE TABLE wellness_daily (date TEXT, utc_offset_min INTEGER)")
        con.execute("INSERT INTO wellness_daily VALUES ('2026-12-19', 60)")
        con.executemany("INSERT INTO activities VALUES (?,?,?,?,?,?,?)", [
            ("g1", "Palma Running", "running", "2026-12-19", "2026-12-19 10:22:29", 4801, encode(TRACK)),
            ("g2", "Trainer", "indoor_cycling", "2026-12-19", "2026-12-19 18:00:00", 3600, encode(TRACK)),
            ("g3", "Gym", "strength_training", "2026-12-19", "2026-12-19 19:00:00", 3600, None)])
        con.commit()
        con.close()

    def tearDown(self):
        self.tmp.cleanup()

    def test_phone_at_home_shows_the_run(self):
        out = activity_routes.features("2026-12-19", phone([HOME] * 3), self.db)
        self.assertEqual(len(out), 1)            # the indoor ride and the gym have no route
        p = out[0]["properties"]
        self.assertEqual((p["activity_id"], p["activity_route"], p["passing"]), ("g1", True, True))
        self.assertEqual(p["segment_start"], "2026-12-19T09:22:29Z")       # local 10:22 at UTC+1
        self.assertEqual(out[0]["geometry"]["coordinates"][0], [2.650, 39.570])

    def test_phone_carried_adds_nothing(self):
        self.assertEqual(activity_routes.features("2026-12-19", phone(TRACK[::3]), self.db), [])

    def test_no_phone_at_all_still_shows_it(self):
        self.assertEqual(len(activity_routes.features("2026-12-19", [], self.db)), 1)


if __name__ == "__main__":
    unittest.main()
