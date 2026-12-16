"""Bikes: the seeded history, usage windows (narrowest wins), picks, weight → estimated power, per-bike numbers."""

import sqlite3
import unittest

from tests.helpers import ROOT
from domains.training import bikes as b


def _db():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript((ROOT / "infrastructure/db/schema.sql").read_text())
    c.execute("""CREATE TABLE training_blocks (id INTEGER PRIMARY KEY, goal_id INT, kind TEXT, name TEXT,
                 start_date TEXT, end_date TEXT, days_json TEXT, changes_json TEXT, created_at TEXT)""")
    c.execute("INSERT INTO training_blocks (goal_id, name, start_date, end_date) VALUES (1, 'Taiwan tour', '2026-11-03', '2026-11-12')")
    rides = [("g1", "2025-06-01", "gravel_cycling", 60000, 600, 10800),
             ("g2", "2025-09-01", "road_biking", 100000, 1800, 12600),
             ("g3", "2026-11-05", "cycling", 120000, 2500, 21600),
             ("g4", "2026-12-01", "indoor_cycling", 30000, 0, 3600),
             ("g5", "2026-12-02", "running", 10000, 50, 3000)]
    for i, d, t, m, up, s in rides:
        c.execute("INSERT INTO activities (id, date, source, activity_type, name, distance_meters, elevation_gain_meters, "
                  "moving_time_seconds) VALUES (?, ?, 'garmin', ?, ?, ?, ?, ?)", (i, d, t, i, m, up, s))
    b.seed(c)
    return c


class BikesTest(unittest.TestCase):
    def setUp(self):
        self.c = _db()
        self.ids = {r["name"]: r["id"] for r in self.c.execute("SELECT id, name FROM bikes")}

    def bike(self, aid):
        x = b.bike_of(self.c, aid)
        return x["bike"]["name"] if x and x["bike"] else None

    def test_seeded_history(self):
        self.assertEqual(self.bike("g1"), "Megamo Jakar 30")
        self.assertEqual(self.bike("g2"), "Pinarello Razha")
        self.assertEqual(self.bike("g3"), "Taiwan Rental")      # narrower window wins
        self.assertIsNone(self.bike("g4"))                       # indoor: no bike unless picked
        self.assertIsNone(b.bike_of(self.c, "g5"))               # not a ride
        b.seed(self.c)                                           # once only
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM bikes").fetchone()[0], 3)

    def test_new_bike_and_picks(self):
        b.save(self.c, {"name": "Canyon Grail", "kind": "gravel", "used_from": "2026-11-20"})
        self.assertEqual(self.bike("g2"), "Pinarello Razha")
        b.pick(self.c, ["g2"], self.ids["Megamo Jakar 30"])
        self.assertEqual(self.bike("g2"), "Megamo Jakar 30")
        self.assertTrue(b.bike_of(self.c, "g2")["picked"])
        b.pick(self.c, ["g2"], None, auto=True)
        self.assertEqual(self.bike("g2"), "Pinarello Razha")
        b.pick(self.c, ["g4"], self.ids["Pinarello Razha"])     # the trainer ride, picked
        self.assertEqual(self.bike("g4"), "Pinarello Razha")

    def test_weight_feeds_power_and_overview(self):
        from domains.training.est_power import BIKE_KG, bike_kg
        self.assertEqual(bike_kg(self.c, "g2"), BIKE_KG)
        b.save(self.c, {"weight_kg": 7.8}, self.ids["Pinarello Razha"])
        self.assertEqual(bike_kg(self.c, "g2"), 9.3)
        o = {x["name"]: x for x in b.overview(self.c)["bikes"]}
        self.assertEqual(o["Pinarello Razha"]["km"], 100)
        self.assertEqual(o["Pinarello Razha"]["speed"], 28.6)
        self.assertEqual(o["Taiwan Rental"]["rides"], 1)
        self.assertEqual(b.overview(self.c)["unassigned"], {"rides": 1, "indoor": 1})
        b.delete(self.c, self.ids["Taiwan Rental"])
        self.assertEqual(self.bike("g3"), "Pinarello Razha")


    def test_wrapped_follows_the_bike(self):
        from datetime import date
        from domains.insights import wrapped as w
        c = self.c
        c.execute("INSERT INTO life_events (id, event_date, label, type) VALUES (1, '2025-08-20', 'Second bicycle', 'other')")
        out = w.wrapped(c, "event:1", today=date(2026, 12, 16))
        since = next(x for x in out["cards"] if x["id"] == "since")
        self.assertIn("Pinarello Razha", since["eyebrow"])
        self.assertEqual(since["value"], "100")                # only the Pinarello ride (g2), not the Megamo
        c.execute("INSERT INTO days (date, mood) VALUES ('2026-11-05', 8)")
        y = w.wrapped(c, "year:2026", today=date(2026, 12, 16))
        self.assertEqual(next(x for x in y["cards"] if x["id"] == "bikes")["value"], "Taiwan Rental")


    def test_clearing_dates_keeps_the_rides(self):
        b.save(self.c, {"used_to": None}, self.ids["Megamo Jakar 30"])   # the edit that lost them
        self.assertEqual(self.bike("g1"), "Megamo Jakar 30")            # no dated bike covers Jun 2025
        self.assertEqual(self.bike("g2"), "Pinarello Razha")
        self.assertIsNone(self.bike("g4"))                               # indoor still none


if __name__ == "__main__":
    unittest.main()
