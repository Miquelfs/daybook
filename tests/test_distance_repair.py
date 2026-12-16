"""Rides that took Strava's track but kept the watch's distance; watch parts merged; unlinked Strava copies."""

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from tests.helpers import ROOT
from domains.health import distance_repair as dr
from domains.health.geo import encode


def _line(lat0, lng0, km):
    """A straight north-south line of ~km kilometres."""
    n = 200
    return encode([(lat0 + i * (km / 111.0) / n, lng0) for i in range(n + 1)])


class RepairTest(unittest.TestCase):
    def setUp(self):
        c = sqlite3.connect(":memory:")
        c.row_factory = sqlite3.Row
        c.executescript((ROOT / "infrastructure/db/schema.sql").read_text())
        c.executescript("ALTER TABLE activities ADD COLUMN user_notes TEXT; ALTER TABLE activities ADD COLUMN user_rating INT;")
        ins = ("INSERT INTO activities (id, date, source, strava_id, activity_type, name, start_time, duration_seconds, "
               "moving_time_seconds, distance_meters, elevation_gain_meters, polyline) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)")
        c.execute(ins, ("garmin_1", "2024-03-25", "garmin", "111", "cycling", "Girona Cycling", "2024-03-25T07:00:00",
                        8193, None, 46600, 300, _line(41.98, 2.82, 118)))
        c.execute(ins, ("garmin_2", "2024-04-12", "garmin", "222", "cycling", "Das Cycling", "2024-04-12T09:00:00",
                        1500, 1400, 10800, 100, _line(42.4, 1.8, 24.8)))
        c.execute(ins, ("garmin_3", "2024-04-12", "garmin", None, "cycling", "Das Cycling", "2024-04-12T09:40:00",
                        1600, 1500, 11800, 120, None))
        c.execute(ins, ("garmin_4", "2026-06-01", "garmin", None, "cycling", "Palma Cycling", "2026-06-01T07:00:00",
                        20025, 19923, 151700, 2400, None))
        c.execute(ins, ("strava_333", "2026-06-01", "strava", None, "cycling", "Palma", "2026-06-01T07:02:00",
                        20000, 19900, 151700, 2380, None))
        self.c = c
        self.raw = Path(tempfile.mkdtemp())
        (self.raw / "strava_111.json").write_text(json.dumps(
            {"distance": 120300, "moving_time": 18000, "elapsed_time": 21000, "total_elevation_gain": 1450}))

    def test_repair(self):
        fixes = dr.strava_tracks(self.c, self.raw)
        self.assertEqual([f["id"] for f in fixes], ["garmin_1", "garmin_2"])
        self.assertEqual(fixes[1]["parts"][0]["id"], "garmin_3")       # the watch's second half
        links = dr.unlinked_copies(self.c)
        self.assertEqual([(l["strava"], l["garmin"]) for l in links], [("strava_333", "garmin_4")])
        dr.apply(self.c, fixes, links)
        g1 = self.c.execute("SELECT * FROM activities WHERE id='garmin_1'").fetchone()
        self.assertEqual((g1["distance_meters"], g1["moving_time_seconds"], g1["elevation_gain_meters"]), (120300, 18000, 1450))
        g2 = self.c.execute("SELECT * FROM activities WHERE id='garmin_2'").fetchone()
        self.assertAlmostEqual(g2["distance_meters"] / 1000, 24.8, delta=0.5)   # no raw: the track's length
        self.assertEqual(g2["moving_time_seconds"], 2900)                       # both parts
        self.assertIsNone(self.c.execute("SELECT 1 FROM activities WHERE id='garmin_3'").fetchone())
        self.assertEqual(self.c.execute("SELECT kept_id FROM activity_duplicates WHERE dropped_id='garmin_3'").fetchone()[0], "garmin_2")
        self.assertEqual(self.c.execute("SELECT strava_id FROM activities WHERE id='garmin_4'").fetchone()[0], "333")
        self.assertEqual((dr.strava_tracks(self.c, self.raw), dr.unlinked_copies(self.c)), ([], []))   # idempotent


if __name__ == "__main__":
    unittest.main()
