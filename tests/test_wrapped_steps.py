"""Steps by week / month / year, and Wrapped: occasions and the cards a window turns into."""

import sqlite3
import unittest
from datetime import date, timedelta

from tests.helpers import ROOT
from domains.health import steps
from domains.insights import wrapped as w


def _db():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript((ROOT / "infrastructure/db/schema.sql").read_text())
    return c


class StepsTest(unittest.TestCase):
    def test_periods_bests_and_streak(self):
        c = _db()
        today = date(2026, 12, 16)
        d = date(2025, 1, 1)
        while d < today:
            n = 12000 if d >= date(2026, 12, 10) else 6000
            c.execute("INSERT INTO daily_stats (date, steps) VALUES (?, ?)", (d.isoformat(), n))
            d += timedelta(days=1)
        c.execute("INSERT INTO daily_stats (date, steps) VALUES (?, ?)", (today.isoformat(), 500))   # today: ignored
        r = steps.report(c, today)
        week = next(p for p in r["periods"] if p["key"] == "week")
        self.assertEqual(week["avg"], 12000)                     # Mon 14 + Tue 15
        self.assertEqual(week["prev_avg"], 6000)                 # last week up to the same weekday: Mon 7 + Tue 8
        self.assertEqual(r["streak"], {"current": 6, "longest": 6})
        self.assertEqual(r["best"]["day"]["steps"], 12000)
        self.assertEqual([y["year"] for y in r["years"]], [2025, 2026])
        self.assertTrue(r["years"][1]["partial"])
        self.assertEqual(len(r["weeks"]), 52)
        self.assertEqual(len(r["months"]), 24)

    def test_empty(self):
        self.assertEqual(steps.report(_db(), date(2026, 12, 16))["periods"], [])


class WrappedTest(unittest.TestCase):
    def setUp(self):
        self.c = c = _db()
        c.execute("INSERT INTO user_profile (id, birthdate) VALUES (1, '1992-03-10')")
        d = date(2025, 6, 1)
        while d < date(2026, 12, 16):
            c.execute("INSERT INTO days (date, mood, energy) VALUES (?, ?, ?)", (d.isoformat(), 7 if d.day != 5 else 9, 6))
            c.execute("INSERT INTO daily_stats (date, steps) VALUES (?, ?)", (d.isoformat(), 8000))
            d += timedelta(days=1)
        c.execute("INSERT INTO activities (id, date, source, activity_type, name, duration_seconds, distance_meters, elevation_gain_meters) "
                  "VALUES ('garmin_1', '2026-04-05', 'garmin', 'road_biking', 'Sa Calobra', 18000, 150000, 3200)")
        c.execute("INSERT INTO trips (start_date, end_date, auto_name, countries_json) VALUES ('2026-11-01', '2026-11-12', 'Taiwan', '[\"Taiwan\"]')")
        c.execute("INSERT INTO trips (start_date, end_date, auto_name, countries_json) VALUES ('2025-08-01', '2025-08-03', 'Lisbon', '[\"Portugal\"]')")
        c.execute("INSERT INTO life_events (id, event_date, label, type) VALUES (7, '2025-09-01', 'Moved to Palma', 'other')")
        c.execute("INSERT INTO tags (id, slug, name, category) VALUES (1, 'outdoors', 'Outdoors', 'x'), (2, 'alcohol', 'Alcohol', 'x')")
        c.execute("INSERT INTO day_tags (date, tag_id) VALUES ('2026-04-05', 1), ('2026-04-06', 1), ('2026-04-06', 2)")
        c.execute("INSERT INTO contacts (id, name) VALUES (1, 'Alice')")
        c.execute("INSERT INTO day_companions (date, contact_id) VALUES ('2026-04-05', 1)")

    def test_occasions(self):
        occ = w.occasions(self.c, date(2026, 12, 21))
        keys = [o["key"] for o in occ]
        self.assertIn("year:2026", keys)
        self.assertIn("year:2025", keys)                      # Jun–Dec 2025: enough days
        self.assertIn("birthday:34", keys)                    # 10 Mar 2026 → 9 Mar 2027, so far
        self.assertIn("event:7", keys)                        # a year since 1 Sep 2025 has passed
        self.assertIn("decade:2020", keys)
        self.assertEqual(w.pick_fresh(occ)["key"], "year:2026")   # from 20 Dec
        self.assertIsNone(w.pick_fresh(w.occasions(self.c, date(2026, 12, 1))))
        on_bday = w.occasions(self.c, date(2026, 3, 15))
        self.assertEqual(w.pick_fresh(on_bday)["key"], "birthday:33")

    def test_cards(self):
        out = w.wrapped(self.c, "year:2026", today=date(2026, 12, 16))
        ids = [c["id"] for c in out["cards"]]
        self.assertEqual(ids[0], "cover")
        for k in ("steps", "sport", "mood", "habits", "people", "travel", "best"):
            self.assertIn(k, ids)
        travel = next(c for c in out["cards"] if c["id"] == "travel")
        self.assertIn("Taiwan", travel["items"][1]["value"])          # first time
        best = next(c for c in out["cards"] if c["id"] == "best")
        self.assertEqual(best["href"], "/day/2026-12-05")             # mood 9, latest such day
        sport = next(c for c in out["cards"] if c["id"] == "sport")
        self.assertEqual(sport["items"][-1]["href"], "/activity/garmin_1")
        self.assertIsNone(w.wrapped(self.c, "event:99"))
        self.assertEqual(w.resolve(self.c, "birthday:34", date(2026, 12, 16))["title"], "Your 35th year")


    def test_events_hidden_day_and_bike(self):
        c = self.c
        c.execute("INSERT INTO life_events (id, event_date, label, type) VALUES (8, '2025-07-01', 'Grandad passed away', 'loss')")
        c.execute("INSERT INTO life_events (id, event_date, label, type) VALUES (9, '2025-07-10', 'Second bicycle', 'other')")
        c.execute("INSERT INTO life_events (id, event_date, label, type, wrapped) VALUES (10, '2025-07-20', 'Second marathon Napoli', 'achievement', 'day')")
        c.execute("INSERT INTO activities (id, date, source, activity_type, name, duration_seconds, distance_meters) "
                  "VALUES ('garmin_2', '2025-07-20', 'garmin', 'running', 'Napoli Marathon', 12000, 42195)")
        for i, d in enumerate(("2025-08-01", "2025-09-01", "2026-02-01")):
            c.execute("INSERT INTO activities (id, date, source, activity_type, name, duration_seconds, distance_meters, elevation_gain_meters) "
                      "VALUES (?, ?, 'garmin', 'gravel_cycling', 'Ride', 10800, ?, 900)", (f"garmin_r{i}", d, 80000 + i * 10000))
        keys = [o["key"] for o in w.occasions(c, date(2026, 12, 16))]
        self.assertNotIn("event:8", keys)                     # a loss stays out
        self.assertIsNone(w.resolve(c, "event:8", date(2026, 12, 16)))
        self.assertIn("event:9", keys)

        napoli = w.wrapped(c, "event:10", today=date(2026, 12, 16))
        ids = [x["id"] for x in napoli["cards"]]
        self.assertEqual(ids[:2], ["cover", "day_activity"])   # the day, not the year in between
        self.assertNotIn("since", ids)
        self.assertEqual(napoli["cards"][1]["value"], "42.2")
        self.assertIn("/km", napoli["cards"][1]["line"])

        bike = w.wrapped(c, "event:9", today=date(2026, 12, 16))
        since = next(x for x in bike["cards"] if x["id"] == "since")
        self.assertEqual(since["value"], "420")                # 3 gravel rides + Sa Calobra (Apr 2026), only rides
        self.assertIn("since_far", [x["id"] for x in bike["cards"]])

        year = w.wrapped(c, "year:2025", today=date(2026, 12, 16))
        ms = next((x for x in year["cards"] if x["id"] == "milestones"), None)
        self.assertNotIn("Grandad", str(ms))

    def test_tags_only_from_2026(self):
        self.c.execute("INSERT INTO day_tags (date, tag_id) VALUES ('2025-07-05', 1), ('2025-07-06', 1)")
        y25 = w.wrapped(self.c, "year:2025", today=date(2026, 12, 16))
        self.assertNotIn("habits", [x["id"] for x in y25["cards"]])
        y26 = w.wrapped(self.c, "year:2026", today=date(2026, 12, 16))
        self.assertEqual(next(x for x in y26["cards"] if x["id"] == "habits")["line"], "2 days")


    def test_hidden_tags_stay_out(self):
        self.c.execute("UPDATE tags SET wrapped_hidden = 1 WHERE slug = 'outdoors'")
        y26 = w.wrapped(self.c, "year:2026", today=date(2026, 12, 16))
        self.assertNotIn("Outdoors", str(y26["cards"]))


if __name__ == "__main__":
    unittest.main()
