"""Life in weeks: a 90-year grid, ongoing periods coloured up to now, a year in numbers."""

import sqlite3
import unittest
from datetime import date, timedelta

from tests.helpers import ROOT

try:
    from infrastructure.api.routers.life import LIFE_YEARS, get_grid, get_year
except ImportError:                       # FastAPI not installed (Mac) — router tests skip
    get_grid = None


@unittest.skipIf(get_grid is None, "FastAPI not installed")
class GridTest(unittest.TestCase):
    def setUp(self):
        c = sqlite3.connect(":memory:")
        c.row_factory = sqlite3.Row
        c.executescript((ROOT / "infrastructure/db/schema.sql").read_text())
        c.execute("INSERT INTO user_profile (id, birthdate) VALUES (1, '1997-03-11')")
        c.execute("INSERT INTO life_periods (label, category, layer, color, start_date, end_date) "
                  "VALUES ('Palma', 'location', 'main', 'red-500', ?, NULL)",
                  ((date.today() - timedelta(days=400)).isoformat(),))
        self.c = c

    def test_ninety_years(self):
        g = get_grid(self.c)
        self.assertEqual(LIFE_YEARS, 90)
        self.assertEqual(len(g.cells), 90 * 52)
        self.assertEqual(max(c.row for c in g.cells), 89)

    def test_an_ongoing_period_colours_last_week_and_this_one(self):
        cells = get_grid(self.c).cells
        i = next(i for i, c in enumerate(cells) if c.is_current)
        self.assertTrue(cells[i - 1].is_past)
        self.assertEqual([p.label for p in cells[i - 1].periods], ["Palma"])      # was black
        self.assertEqual([p.label for p in cells[i].periods], ["Palma"])
        self.assertEqual(cells[i + 1].periods, [])                                  # the future stays open


    def test_a_year_in_numbers(self):
        c = self.c
        c.execute("INSERT INTO days (date, mood, energy) VALUES ('2024-05-01', 8, 6), ('2024-05-02', 6, 7), "
                  "('2025-04-01', 2, 2)")
        c.execute("INSERT INTO trips (start_date, end_date, return_date, countries_json, auto_name) "
                  "VALUES ('2024-06-10', '2024-06-14', '2024-06-15', '[\"Portugal\"]', 'Portugal · 5 days')")
        c.execute("INSERT INTO activities (id, date, source, activity_type, duration_seconds, distance_meters, raw_payload) "
                  "VALUES ('garmin_1', '2024-07-01', 'garmin', 'cycling', 7200, 60000, '{}')")
        y = get_year(27, c)                       # 11 Mar 2024 → 10 Mar 2025
        self.assertEqual((y["start"], y["end"], y["state"]), ("2024-03-11", "2025-03-10", "past"))
        self.assertEqual(y["mood"], {"days": 2, "avg": 7.0, "energy": 6.5})
        self.assertEqual((y["trips"]["count"], y["trips"]["nights"], y["trips"]["countries"]), (1, 5, ["Portugal"]))
        self.assertEqual((y["sport"]["activities"], y["sport"]["hours"], y["sport"]["km"]), (1, 2, 60))
        self.assertEqual(get_year(60, c)["state"], "ahead")


if __name__ == "__main__":
    unittest.main()
